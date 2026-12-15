//go:build linux || darwin

package node

import (
	"errors"
	"os"
	"path/filepath"
	"syscall"
)

var ErrBusy = errors.New("state directory already has a local owner")

func lockState(directory string) (*os.File, error) {
	fd, err := syscall.Open(filepath.Join(directory, ".edge-node.lock"), syscall.O_CREAT|syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		return nil, ErrInput
	}
	f := os.NewFile(uintptr(fd), "state lease")
	if err = syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		f.Close()
		return nil, ErrBusy
	}
	return f, nil
}

func unlockState(f *os.File) {
	syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
	f.Close()
	// Keep the inode: unlinking it would allow two different process leases.
}
