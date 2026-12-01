//go:build !windows

package main

// Named pipes are created with mkfifo, which Windows does not have.

import (
	"path/filepath"
	"syscall"
	"testing"
)

func TestThumbnailRejectsANamedPipeInsteadOfBlockingOnIt(t *testing.T) {
	fifo := filepath.Join(t.TempDir(), "pipe.jpg")
	if err := syscall.Mkfifo(fifo, 0o600); err != nil {
		t.Skipf("cannot create a FIFO here: %v", err)
	}
	requireInvalidFileError(t, thumbEvents(t, fifo))
}
