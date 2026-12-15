// Package node wires one local owner to the existing native learning SDK.
// Learning, routing, persistence and recovery remain native operations.
package node

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"sync"
	"unicode/utf8"

	chronos "github.com/AtomGradient/Chronos/core/sdks/go"
)

const MaxRequestBytes = 1 << 20

var ErrInput = errors.New("invalid local input")

type Config struct {
	StateDir       string       `json:"state_dir"`
	ContractFile   string       `json:"contract_file"`
	ProjectionKey  string       `json:"projection_key"`
	SketchKey      string       `json:"sketch_key"`
	OwnerKey       string       `json:"owner_key"`
	RawDimension   int32        `json:"raw_dimension"`
	ModelDimension int32        `json:"model_dimension"`
	AllowRollback  bool         `json:"allow_rollback"`
	Cloud          *CloudConfig `json:"cloud,omitempty"`
}

// Decode rejects duplicate keys, invalid UTF-8 and unknown fields. It does not
// interpret event content or implement any learning/routing rules.
func Decode(data []byte, out any) error {
	if !utf8.Valid(data) {
		return ErrInput
	}
	d := json.NewDecoder(bytes.NewReader(data))
	var walk func(int) error
	walk = func(depth int) error {
		if depth > 32 {
			return ErrInput
		}
		t, err := d.Token()
		if err != nil {
			return ErrInput
		}
		if delim, ok := t.(json.Delim); ok {
			if delim != '{' && delim != '[' {
				return ErrInput
			}
			seen := map[string]bool{}
			for d.More() {
				if delim == '{' {
					k, err := d.Token()
					if err != nil {
						return ErrInput
					}
					key, ok := k.(string)
					if !ok || seen[key] {
						return ErrInput
					}
					seen[key] = true
				}
				if err := walk(depth + 1); err != nil {
					return err
				}
			}
			if _, err := d.Token(); err != nil {
				return ErrInput
			}
		}
		return nil
	}
	if err := walk(0); err != nil {
		return err
	}
	if _, err := d.Token(); err != io.EOF {
		return ErrInput
	}
	d = json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if err := d.Decode(out); err != nil {
		return ErrInput
	}
	return nil
}

type Node struct {
	runtime   *chronos.Runtime
	directory string
	lock      *os.File
	bgMu      sync.Mutex
	bgCancel  context.CancelFunc
	mu        sync.Mutex
	closed    bool
	reloadErr error
	cloud     nodeCloud
}

func readBounded(path string, private bool) ([]byte, error) {
	st, err := os.Lstat(path)
	if err != nil || !st.Mode().IsRegular() || st.Size() > 16<<10 ||
		(private && st.Mode().Perm()&0077 != 0) {
		return nil, ErrInput
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, ErrInput
	}
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, (16<<10)+1))
	if err != nil || len(b) > 16<<10 {
		return nil, ErrInput
	}
	return b, nil
}

// Open requires an explicit owner-private config. Relative paths resolve next
// to that config. No credentials, model assets or state are downloaded/created
// automatically except the requested local H/C state directory.
func Open(configFile string) (*Node, error) {
	b, err := readBounded(configFile, true)
	if err != nil {
		return nil, err
	}
	var cfg Config
	err = Decode(b, &cfg)
	for i := range b {
		b[i] = 0
	}
	if err != nil || cfg.StateDir == "" || cfg.ContractFile == "" {
		return nil, ErrInput
	}
	base, err := filepath.Abs(filepath.Dir(configFile))
	if err != nil {
		return nil, ErrInput
	}
	resolve := func(p string) string {
		if filepath.IsAbs(p) {
			return p
		}
		return filepath.Join(base, p)
	}
	cfg.StateDir = resolve(cfg.StateDir)
	manifest, err := readBounded(resolve(cfg.ContractFile), false)
	if err != nil {
		return nil, err
	}
	rt, err := chronos.New(chronos.Config{RawDimension: cfg.RawDimension, ModelDimension: cfg.ModelDimension,
		ProjectionKey: cfg.ProjectionKey, SketchKey: cfg.SketchKey, OwnerKey: cfg.OwnerKey, VersionContract: manifest})
	if err != nil {
		return nil, err
	}
	// The native H/C directory must contain only native lifecycle files. Keep
	// the process lease in the owning node directory, outside that safety domain.
	n := &Node{runtime: rt, directory: filepath.Join(cfg.StateDir, "hc")}
	if err = os.MkdirAll(cfg.StateDir, 0700); err != nil {
		n.Close()
		return nil, ErrInput
	}
	st, err := os.Lstat(cfg.StateDir)
	if err != nil || !st.IsDir() || st.Mode().Perm()&0077 != 0 {
		n.Close()
		return nil, ErrInput
	}
	n.lock, err = lockState(cfg.StateDir)
	if err != nil {
		n.Close()
		return nil, err
	}
	if _, err = rt.OpenState(n.directory, cfg.AllowRollback); err != nil {
		n.Close()
		return nil, err
	}
	if err = n.openCloud(cfg, resolve); err != nil {
		n.Close()
		return nil, err
	}
	return n, nil
}

func (n *Node) setBackgroundCancel(cancel context.CancelFunc) {
	n.bgMu.Lock()
	n.bgCancel = cancel
	n.bgMu.Unlock()
}

func (n *Node) cancelBackground() {
	n.bgMu.Lock()
	cancel := n.bgCancel
	n.bgMu.Unlock()
	if cancel != nil {
		cancel()
	}
}

func (n *Node) Close() {
	n.cancelBackground()
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.closed {
		return
	}
	n.closed = true
	if n.cloud.space != nil {
		n.cloud.space.Close()
	}
	if n.cloud.lease != nil {
		n.cloud.lease.Close()
	}
	n.cloud = nodeCloud{}
	if n.runtime != nil {
		n.runtime.Close()
	}
	if n.lock != nil {
		unlockState(n.lock)
	}
}

type Request struct {
	ID        string         `json:"id"`
	Op        string         `json:"op"`
	Event     *chronos.Event `json:"event,omitempty"`
	Query     *chronos.Query `json:"query,omitempty"`
	VersionID string         `json:"version_id,omitempty"`
}

type Response struct {
	ID        string `json:"id"`
	OK        bool   `json:"ok"`
	Result    any    `json:"result,omitempty"`
	ErrorCode int32  `json:"error_code,omitempty"`
}

func Code(err error) int32 {
	var native *chronos.NativeError
	if errors.As(err, &native) {
		return native.Code
	}
	if errors.Is(err, ErrBusy) {
		return -16
	}
	if errors.Is(err, chronos.ErrClosed) {
		return -9
	}
	var cloud *chronos.CloudError
	if errors.As(err, &cloud) {
		return -int32(cloud.Status)
	}
	if errors.Is(err, chronos.ErrCloudUnavailable) || errors.Is(err, context.DeadlineExceeded) {
		return -503
	}
	return -22
}

func (n *Node) handle(ctx context.Context, q Request) Response {
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.closed {
		return Response{ID: q.ID, ErrorCode: Code(chronos.ErrClosed)}
	}
	var result any
	var err error
	switch {
	case q.Op == "status" && q.Event == nil && q.Query == nil && q.VersionID == "":
		if n.reloadErr != nil {
			return Response{ID: q.ID, ErrorCode: Code(n.reloadErr)}
		}
		result, err = n.runtime.Status()
	case q.Op == "learn" && q.Event != nil && q.Query == nil && q.VersionID == "" && n.reloadErr == nil:
		result, err = n.runtime.Learn(n.directory, *q.Event)
	case q.Op == "reinterpret" && q.Event != nil && q.Query == nil && q.VersionID == "" && n.reloadErr == nil:
		result, err = n.runtime.Reinterpret(n.directory, *q.Event)
	case q.Op == "plan" && q.Query != nil && q.Event == nil && q.VersionID == "" && n.reloadErr == nil:
		result, err = n.runtime.Plan(*q.Query)
	case q.Event == nil && q.Query == nil:
		result, err = n.handleCloud(ctx, q)
	default:
		err = ErrInput
	}
	if err != nil {
		return Response{ID: q.ID, ErrorCode: Code(err)}
	}
	return Response{ID: q.ID, OK: true, Result: result}
}

// Serve is a local development stdio adapter, not an external RPC protocol.
// Cancellation closes input and closable output to unblock stdio; an admitted
// native atomic transaction finishes before the node and process lease close.
func (n *Node) Serve(ctx context.Context, in io.ReadCloser, out io.Writer) error {
	runCtx, cancelRun := context.WithCancel(ctx)
	n.setBackgroundCancel(cancelRun)
	var bg sync.WaitGroup
	if n.hasAutoLeaseRenew() {
		bg.Add(1)
		go func() {
			defer bg.Done()
			n.runAutoLeaseRenew(runCtx)
		}()
	}
	defer func() {
		cancelRun()
		bg.Wait()
		n.setBackgroundCancel(nil)
	}()
	done := make(chan struct{})
	defer close(done)
	go func() {
		select {
		case <-ctx.Done():
			in.Close()
			if c, ok := out.(io.Closer); ok {
				c.Close()
			}
		case <-done:
		}
	}()
	s := bufio.NewScanner(in)
	s.Buffer(make([]byte, 4096), MaxRequestBytes)
	e := json.NewEncoder(out)
	for s.Scan() {
		if ctx.Err() != nil {
			return nil
		}
		var q Request
		r := Response{ErrorCode: -22}
		if Decode(s.Bytes(), &q) == nil {
			r = n.handle(ctx, q)
		}
		if err := e.Encode(r); err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return ErrInput
		}
	}
	if ctx.Err() != nil {
		return nil
	}
	if s.Err() != nil {
		return ErrInput
	}
	return nil
}
