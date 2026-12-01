// Package trusted upstream VCI component descriptions without a running bus.
package main

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/danos/vci/conf"
)

func write(root, dir, name string, data []byte) error {
	target := filepath.Join(root, dir)
	if err := os.MkdirAll(target, 0755); err != nil {
		return err
	}
	return os.WriteFile(filepath.Join(target, name), data, 0644)
}

func stage(root, input string) error {
	data, err := os.ReadFile(input)
	if err != nil {
		return err
	}
	c, err := conf.ParseConfiguration(data)
	if err != nil {
		return err
	}
	base := filepath.Base(input)
	name := strings.TrimSuffix(base, ".component")
	if err := write(root, "usr/lib/vci/components", base, data); err != nil {
		return err
	}
	const units = "usr/lib/systemd/system"
	unit := name + ".service"
	if name == "yangd" {
		// configd starts the YANG component in its own process.
		unit = "configd.service"
	} else if err := write(root, units, unit, c.GenerateSystemdService()); err != nil {
		return err
	}
	services := []conf.DbusService{c}
	var models []string
	for key := range c.ModelByName {
		models = append(models, key)
	}
	sort.Strings(models)
	for _, key := range models {
		services = append(services, c.ModelByName[key])
	}
	for _, service := range services {
		prefix := service.FilePrefix()
		if err := write(root, "usr/share/vci/dbus-services", prefix+".service", service.GenerateDbusService()); err != nil {
			return err
		}
		if err := write(root, "usr/share/vci/bus.d", prefix+".conf", service.GenerateDbusConfig()); err != nil {
			return err
		}
		if err := os.Symlink(unit, filepath.Join(root, units, prefix+".service")); err != nil {
			return err
		}
	}
	return nil
}

func main() {
	if len(os.Args) < 3 {
		fmt.Fprintln(os.Stderr, "usage: stage-components pkgdir component...")
		os.Exit(2)
	}
	for _, file := range os.Args[2:] {
		if err := stage(os.Args[1], file); err != nil {
			fmt.Fprintf(os.Stderr, "%s: %v\n", file, err)
			os.Exit(1)
		}
	}
}
