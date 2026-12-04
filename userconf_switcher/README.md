# userconf_switcher

Copies the selected `user.conf*` file to `~/qboo/mnt/fat/user.conf`.

```sh
userconf_switcher                   # interactive menu (arrows/j/k, Enter to apply, q to quit)
userconf_switcher user.conf.preprod # apply by name or line number
userconf_switcher -d other/folder   # use another folder (or set USERCONF_DIR)
```

The script finds every file with a name that starts with `user.conf` in `~/userconfs` and its subfolders. The menu shows the path of each file relative to that folder. A `*` marks the file that has the same content as the current `user.conf`.

Example of a `~/userconfs` folder:

```text
~/userconfs/
├── user.conf.ga4
├── user.conf.ga4.debugtools
├── user.conf.preprod
└── prod/
    └── user.conf.prod
```

The menu for this folder:

```text
    1 prod/user.conf.prod
*   2 user.conf.ga4
    3 user.conf.ga4.debugtools
    4 user.conf.preprod
```

To apply `user.conf.preprod`, run `userconf_switcher user.conf.preprod` or `userconf_switcher 4`. To apply a file in a subfolder, give its relative path: `userconf_switcher prod/user.conf.prod`.
