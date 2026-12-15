package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/AtomGradient/edge-scaffold/daemon/internal/node"
)

func run() int {
	config := flag.String("config", "", "owner-private local configuration file")
	flag.Parse()
	if *config == "" || flag.NArg() != 0 {
		fmt.Fprintln(os.Stderr, "a local --config file is required")
		return 2
	}
	n, err := node.Open(*config)
	if err != nil {
		fmt.Fprintf(os.Stderr, "node startup failed (%d)\n", node.Code(err))
		return 1
	}
	defer n.Close()
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err = n.Serve(ctx, os.Stdin, os.Stdout); err != nil {
		fmt.Fprintf(os.Stderr, "local input/output failed (%d)\n", node.Code(err))
		return 1
	}
	return 0
}

func main() { os.Exit(run()) }
