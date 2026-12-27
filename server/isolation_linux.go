package main

import (
	"errors"
	"fmt"
	"log"
	"os"
	"os/exec"

	"runtime"
	"sync"
	"syscall"
	"unsafe"

	"github.com/creack/pty"
	"golang.org/x/sys/unix"
)

// Apply restrictions on a fresh thread just for fork/exec. Returning without
// UnlockOSThread retires the thread. Neither the server nor other sessions
// should inherit this game's rules. Open the PTY first so the game needs no
// access to other terminals.
func (g *gameServer) startGame(cmd *exec.Cmd, size *pty.Winsize) (*os.File, error) {
	master, slave, err := pty.Open()
	if err != nil {
		return nil, err
	}
	defer slave.Close()
	if err := pty.Setsize(master, size); err != nil {
		master.Close()
		return nil, err
	}
	cmd.Stdin, cmd.Stdout, cmd.Stderr = slave, slave, slave
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true, Setctty: true}
	started := make(chan error, 1)
	go func() {
		runtime.LockOSThread()
		if err := g.restrictGame(cmd.Dir); err != nil {
			started <- fmt.Errorf("isolating game: %w", err)
			return
		}
		started <- cmd.Start()
	}()
	if err := <-started; err != nil {
		master.Close()
		return nil, err
	}
	return master, nil
}

var landlockVersion = sync.OnceValues(func() (int, error) {
	v, _, err := unix.Syscall(unix.SYS_LANDLOCK_CREATE_RULESET, 0, 0, unix.LANDLOCK_CREATE_RULESET_VERSION)
	if err == unix.ENOSYS || err == unix.EOPNOTSUPP || (err == 0 && v < 3) {
		log.Print("Landlock ABI 3 unavailable, game filesystem isolation disabled")
		return 0, nil
	}
	if err != 0 {
		return 0, err
	}
	return int(v), nil
})

func (g *gameServer) restrictGame(home string) error {
	if err := unix.Prctl(unix.PR_CAP_AMBIENT, unix.PR_CAP_AMBIENT_CLEAR_ALL, 0, 0, 0); err != nil {
		return err
	}
	if err := unix.Prctl(unix.PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0); err != nil {
		return err
	}
	abi, err := landlockVersion()
	if err != nil || abi == 0 {
		return err
	}

	// Filesystem rights through TRUNCATE (ABI 3). Newer kernels can also
	// restrict TCP (ABI 4) and signals and abstract Unix sockets (ABI 6).
	attr := unix.LandlockRulesetAttr{Handled_access_fs: (unix.LANDLOCK_ACCESS_FS_TRUNCATE << 1) - 1}
	if abi >= 4 {
		attr.Handled_access_net = unix.LANDLOCK_ACCESS_NET_BIND_TCP | unix.LANDLOCK_ACCESS_NET_CONNECT_TCP
	}
	if abi >= 6 {
		attr.Scoped = unix.LANDLOCK_SCOPE_SIGNAL | unix.LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET
	}
	fd, _, errno := unix.Syscall(unix.SYS_LANDLOCK_CREATE_RULESET, uintptr(unsafe.Pointer(&attr)), unsafe.Sizeof(attr), 0)
	if errno != 0 {
		return errno
	}
	defer unix.Close(int(fd))
	allow := func(path string, access uint64) error {
		parent, err := unix.Open(path, unix.O_PATH|unix.O_CLOEXEC, 0)
		if err != nil {
			return err
		}
		defer unix.Close(parent)
		rule := unix.LandlockPathBeneathAttr{Allowed_access: access, Parent_fd: int32(parent)}
		_, _, errno := unix.Syscall6(unix.SYS_LANDLOCK_ADD_RULE, fd, unix.LANDLOCK_RULE_PATH_BENEATH, uintptr(unsafe.Pointer(&rule)), 0, 0, 0)
		if errno != 0 {
			return errno
		}
		return nil
	}
	const read = unix.LANDLOCK_ACCESS_FS_READ_FILE
	const list = read | unix.LANDLOCK_ACCESS_FS_READ_DIR
	const run = unix.LANDLOCK_ACCESS_FS_EXECUTE
	if err := allow(home, list|unix.LANDLOCK_ACCESS_FS_WRITE_FILE|unix.LANDLOCK_ACCESS_FS_TRUNCATE|
		unix.LANDLOCK_ACCESS_FS_MAKE_REG|unix.LANDLOCK_ACCESS_FS_MAKE_DIR|
		unix.LANDLOCK_ACCESS_FS_REMOVE_FILE|unix.LANDLOCK_ACCESS_FS_REMOVE_DIR); err != nil {
		return err
	}
	if err := allow(g.python, read|run); err != nil {
		return err
	}
	if g.compiled == nil {
		if err := allow(g.archive, read); err != nil {
			return err
		}
	}
	history := g.historyPath()
	for path, access := range map[string]uint64{
		"/usr/lib": list | run, "/lib": list | run, "/lib64": list | run,
		"/usr/local/lib": list, "/usr/share/zoneinfo": list, "/usr/share/terminfo": list,
		"/etc/terminfo": list, "/etc/ld.so.cache": read, "/etc/localtime": read,
		"/dev/null": read | unix.LANDLOCK_ACCESS_FS_WRITE_FILE, "/dev/urandom": read,
		history: read, history + "-wal": read, history + "-shm": read,
	} {
		if err := allow(path, access); err != nil && !errors.Is(err, unix.ENOENT) {
			return fmt.Errorf("%s: %w", path, err)
		}
	}
	_, _, errno = unix.Syscall(unix.SYS_LANDLOCK_RESTRICT_SELF, fd, 0, 0)
	if errno != 0 {
		return errno
	}
	return nil
}
