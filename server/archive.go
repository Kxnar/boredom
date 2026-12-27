package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"time"

	"golang.org/x/sys/unix"
)

// zipimport cannot cache bytecode back into a read-only zipapp. Compile it
// once with the same interpreter that will run it. Use fixed temporary file
// names rather than extracting paths from the archive.
const compileZip = `
import pathlib, py_compile, sys, tempfile, zipfile
with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(sys.argv[1]) as src, \
        zipfile.ZipFile(sys.stdout.buffer, "w") as dest:
    source = pathlib.Path(work, "module.py")
    code = pathlib.Path(work, "module.pyc")
    names = set(src.namelist())
    for name in src.namelist():
        # Use bytecode from this interpreter even when the installer bundled
        # its own cache. Duplicate ZIP names would shadow the freshly built file.
        if name.endswith(".pyc") and name[:-1] in names:
            continue
        if name.endswith(".py"):
            source.write_bytes(src.read(name))
            py_compile.compile(str(source), str(code), dfile=name, doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            dest.write(code, name + "c")
        else:
            dest.writestr(name, src.read(name))
`

func compileArchive(python, archive string) (*os.File, error) {
	fd, err := unix.MemfdCreate("boredom.pyz", unix.MFD_CLOEXEC|unix.MFD_ALLOW_SEALING)
	if err != nil {
		return nil, err
	}
	file := os.NewFile(uintptr(fd), "boredom.pyz")
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, "-I", "-S", "-c", compileZip, archive)
	cmd.Env = []string{"LC_ALL=C.UTF-8", "TMPDIR=" + os.TempDir()}
	cmd.Stdout = file
	if err := cmd.Run(); err != nil {
		file.Close()
		return nil, fmt.Errorf("compiling game archive: %w", err)
	}
	// A single immutable copy is shared by every game until server shutdown.
	const seals = unix.F_SEAL_WRITE | unix.F_SEAL_GROW | unix.F_SEAL_SHRINK | unix.F_SEAL_SEAL
	if _, err := unix.FcntlInt(file.Fd(), unix.F_ADD_SEALS, seals); err != nil {
		file.Close()
		return nil, err
	}
	return file, nil
}
