/* Arch appliance routing for the password stack. SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <security/pam_appl.h>
#include <security/pam_modules.h>

struct selection {
    uid_t uid;
    dev_t device;
    ino_t inode;
    bool enrolled;
    char name[];
};

static const char state_key[] = "pam_vyatta_passwd/appliance-owner";

static int protected_directory(int parent, const char *name)
{
    int fd = openat(parent, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    struct stat st;
    if (fd >= 0 && (fstat(fd, &st) || st.st_uid || st.st_gid || (st.st_mode & 0022))) {
        close(fd);
        return -1;
    }
    return fd;
}

static bool valid_name(const char *name)
{
    static const char letters[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_";
    return name[0] && strchr(letters, name[0]) &&
           strspn(name, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789-") == strlen(name);
}

static bool unique_local_account(int etc, const char *name, const struct passwd *account)
{
    int fd = openat(etc, "passwd", O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0)
        return false;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_uid || st.st_gid ||
        (st.st_mode & 0022)) {
        close(fd);
        return false;
    }
    FILE *file = fdopen(fd, "r");
    if (!file) {
        close(fd);
        return false;
    }
    struct passwd storage, *entry;
    char buffer[16384];
    bool found = false;
    int rc;
    while ((rc = fgetpwent_r(file, &storage, buffer, sizeof(buffer), &entry)) == 0 && entry) {
        bool same_name = !strcmp(entry->pw_name, name);
        bool same_uid = entry->pw_uid == account->pw_uid;
        if (!same_name && !same_uid)
            continue;
        if (found || !same_name || !same_uid || entry->pw_gid != account->pw_gid ||
            strcmp(entry->pw_passwd, "x")) {
            fclose(file);
            return false;
        }
        found = true;
    }
    bool complete = (rc == 0 || rc == ENOENT) && feof(file) && !ferror(file);
    fclose(file);
    return complete && found;
}

static int read_marker(const char *name, int etc, int directory,
                       struct selection *current, struct passwd *account)
{
    if (!valid_name(name))
        return PAM_IGNORE;
    int fd = openat(directory, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return errno == ENOENT ? PAM_IGNORE : PAM_SERVICE_ERR;

    struct stat st;
    char text[32], expected[32];
    int status = PAM_SERVICE_ERR;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || (st.st_mode & 07777) != 0600 ||
        st.st_uid || st.st_gid || st.st_nlink != 1 || st.st_size >= (off_t)sizeof(text))
        goto done;
    struct passwd lookup, *resolved;
    char buffer[16384];
    if (getpwnam_r(name, &lookup, buffer, sizeof(buffer), &resolved) || !resolved ||
        strcmp(resolved->pw_name, name) || resolved->pw_uid < 1000 || resolved->pw_uid >= 60000)
        goto done;
    account->pw_uid = resolved->pw_uid;
    account->pw_gid = resolved->pw_gid;
    if (getpwuid_r(account->pw_uid, &lookup, buffer, sizeof(buffer), &resolved) || !resolved ||
        strcmp(resolved->pw_name, name) || resolved->pw_gid != account->pw_gid ||
        !unique_local_account(etc, name, account))
        goto done;
    int length = snprintf(expected, sizeof(expected), "%lu\n", (unsigned long)account->pw_uid);
    if (length != st.st_size || read(fd, text, sizeof(text)) != length ||
        memcmp(text, expected, length))
        goto done;
    current->uid = account->pw_uid;
    current->device = st.st_dev;
    current->inode = st.st_ino;
    current->enrolled = true;
    status = PAM_SUCCESS;
done:
    close(fd);
    return status;
}

static void free_selection(pam_handle_t *pamh, void *data, int status)
{
    (void)pamh;
    (void)status;
    free(data);
}

int appliance_password_owner(pam_handle_t *pamh, int flags, const char **user,
                             struct passwd *account)
{
    const void *service;
    if (pam_get_item(pamh, PAM_SERVICE, &service) != PAM_SUCCESS || !service)
        return PAM_SERVICE_ERR;
    if (strcmp(service, "login") && strcmp(service, "sshd") && strcmp(service, "passwd"))
        return PAM_IGNORE;
    int rc = pam_get_user(pamh, user, NULL);
    if (rc != PAM_SUCCESS)
        return rc;
    const char *name = *user;

    struct selection current = {0};
    int status = PAM_SERVICE_ERR;
    int etc = protected_directory(AT_FDCWD, "/etc");
    if (etc < 0)
        return status;
    int base = protected_directory(etc, "nudanos");
    if (base >= 0) {
        int directory = protected_directory(base, "password-users");
        if (directory >= 0) {
            status = read_marker(name, etc, directory, &current, account);
            close(directory);
        }
        close(base);
    }
    close(etc);
    if (status != PAM_SUCCESS && status != PAM_IGNORE)
        return status;

    if (flags & PAM_PRELIM_CHECK) {
        struct selection *saved = malloc(sizeof(*saved) + strlen(name) + 1);
        if (!saved)
            return PAM_BUF_ERR;
        *saved = current;
        strcpy(saved->name, name);
        int rc = pam_set_data(pamh, state_key, saved, free_selection);
        if (rc != PAM_SUCCESS) {
            free(saved);
            return rc;
        }
    } else {
        const void *data;
        if (!(flags & PAM_UPDATE_AUTHTOK) ||
            pam_get_data(pamh, state_key, &data) != PAM_SUCCESS || !data)
            return PAM_SERVICE_ERR;
        const struct selection *saved = data;
        if (strcmp(saved->name, name) || saved->enrolled != current.enrolled ||
            saved->uid != current.uid || saved->device != current.device ||
            saved->inode != current.inode)
            return PAM_SERVICE_ERR;
    }
    return status;
}
