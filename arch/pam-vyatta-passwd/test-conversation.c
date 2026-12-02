/* Exercise the installed module through Linux-PAM with synthetic tokens. */
#include <security/pam_appl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int respond(int count, const struct pam_message **messages,
                   struct pam_response **responses, void *data)
{
    int *prompts = data;
    struct pam_response *answers = calloc(count, sizeof(*answers));
    if (!answers)
        return PAM_BUF_ERR;
    for (int i = 0; i < count; i++) {
        if (messages[i]->msg_style == PAM_ERROR_MSG)
            fprintf(stderr, "%s\n", messages[i]->msg);
        if (messages[i]->msg_style != PAM_PROMPT_ECHO_OFF)
            continue;
        answers[i].resp = strdup((*prompts)++ == 0 ? "fixture-current" : "fixture-new");
        if (!answers[i].resp) {
            for (int j = 0; j < i; j++)
                free(answers[j].resp);
            free(answers);
            return PAM_BUF_ERR;
        }
    }
    *responses = answers;
    return PAM_SUCCESS;
}

int main(int argc, char **argv)
{
    if (argc != 4)
        return 2;
    int prompts = 0;
    struct pam_conv conv = {respond, &prompts};
    pam_handle_t *handle = NULL;
    int status = pam_start_confdir(argv[3], *argv[2] ? argv[2] : NULL, &conv, argv[1], &handle);
    if (status != PAM_SUCCESS)
        return 2;
    status = pam_chauthtok(handle, 0);
    printf("%d\n", prompts);
    pam_end(handle, status);
    return status;
}
