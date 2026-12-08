# sem-zephyr

Twister builds and runs the semaphore tests of the Zephyr tree (`tests/kernel/semaphore/semaphore` and
`tests/kernel/semaphore/sys_sem` of the tree). A run is for one pinned Zephyr tree. No safety module is
used.

The test `tests/kernel/semaphore/sys_sem` is not in the list. Twister does not select it on `native_sim`
(its `tests.yaml` excludes the arch `posix`), and the SDK of the lab has no toolchain for `qemu_x86`. See
the comment in `tests.txt`.

## Points

One point for each line of `tests.txt`. The id of a point is `<scenario>@<platform>`, for example
`kernel.semaphore@native_sim`. The kind reads the points from the list file. Do not copy them here. The axes
are `root` (zephyr), `path`, `scenario` and `platform`.

## Values

The values are those of `sem-unit`. The generated check of a line is `bad == 0`: each test case passes.

## Subject

The tests of the tree are not in `subject`: the run records the commit of the tree. The list is.
