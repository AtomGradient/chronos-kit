package node

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
	"time"

	chronos "github.com/AtomGradient/Chronos/core/sdks/go"
)

const maxAutoRenewIntervalSeconds int64 = 30 * 24 * 3600

type leaseClient interface {
	Activate(ctx context.Context, model chronos.ModelArtifact, a chronos.Admission, now time.Time) (chronos.LeaseStatus, error)
	Check(model chronos.ModelArtifact, now time.Time) (chronos.LeaseStatus, error)
	Renew(ctx context.Context, model chronos.ModelArtifact, now time.Time) (chronos.LeaseStatus, error)
	Close()
}

type CloudConfig struct {
	Origin  string         `json:"origin"`
	Space   *SpaceConfig   `json:"space,omitempty"`
	Project *ProjectConfig `json:"project,omitempty"`
}

type SpaceConfig struct {
	chronos.SyncConfig
	CredentialFile   string `json:"credential_file"`
	SigningKeyFile   string `json:"signing_key_file"`
	TrustedIssuerSHA string `json:"trusted_issuer_sha256"`
	TrustedIssuerB64 string `json:"trusted_issuer_public_key_b64url"`
}

type ProjectConfig struct {
	chronos.LeaseConfig
	Model                    chronos.ModelArtifact `json:"model"`
	SigningKeyFile           string                `json:"signing_key_file"`
	KeyringFile              string                `json:"platform_keyring_file"`
	CredentialFile           string                `json:"credential_file,omitempty"`
	EnrollmentTicketFile     string                `json:"enrollment_ticket_file,omitempty"`
	SDKVersion               string                `json:"sdk_version"`
	Platform                 string                `json:"platform"`
	AppID                    string                `json:"app_id,omitempty"`
	AutoRenewIntervalSeconds int64                 `json:"auto_renew_interval_seconds,omitempty"`
}

type nodeCloud struct {
	space         *chronos.SpaceSync
	issuer        chronos.IssuerKey
	local         chronos.StateAccess
	lease         leaseClient
	project       ProjectConfig
	renewInterval time.Duration
	leaseRevoked  bool
	nowFn         func() time.Time
}

func (c *nodeCloud) now() time.Time {
	if c.nowFn != nil {
		return c.nowFn()
	}
	return time.Now()
}

func isNativeErrCode(err error, want int32) bool {
	var nativeErr *chronos.NativeError
	return errors.As(err, &nativeErr) && nativeErr.Code == want
}

func isRevokedRenewErr(err error) bool {
	var cloudErr *chronos.CloudError
	if errors.As(err, &cloudErr) && cloudErr.Revoked {
		return true
	}
	return isNativeErrCode(err, -403)
}

func configSecret(path string) (string, error) {
	body, err := readBounded(path, true)
	if err != nil {
		return "", err
	}
	defer clear(body)
	value := strings.TrimSpace(string(body))
	if value == "" {
		return "", ErrInput
	}
	return value, nil
}

func (n *Node) openCloud(cfg Config, resolve func(string) string) error {
	setup := cfg.Cloud
	if setup == nil {
		return nil
	}
	if setup.Space == nil && setup.Project == nil {
		return ErrInput
	}
	client, err := chronos.NewCloud(setup.Origin)
	if err != nil {
		return err
	}
	if space := setup.Space; space != nil {
		if space.CredentialFile == "" || space.SigningKeyFile == "" {
			return ErrInput
		}
		syncConfig := space.SyncConfig
		syncConfig.Credential, err = configSecret(resolve(space.CredentialFile))
		if err != nil {
			return err
		}
		syncConfig.SigningPrivateHex, err = configSecret(resolve(space.SigningKeyFile))
		if err != nil {
			return err
		}
		n.cloud.space, err = chronos.OpenSpaceSync(client, filepath.Join(cfg.StateDir, "cognition-sync"), syncConfig)
		if err != nil {
			return err
		}
		n.cloud.issuer = chronos.IssuerKey{SHA256: space.TrustedIssuerSHA, PublicKey: space.TrustedIssuerB64}
		n.cloud.local = chronos.StateAccess{
			Directory: n.directory, RawDimension: cfg.RawDimension, ModelDimension: cfg.ModelDimension,
			ProjectionKey: cfg.ProjectionKey, SketchKey: cfg.SketchKey, OwnerKey: cfg.OwnerKey,
		}
	}
	if project := setup.Project; project != nil {
		if project.SigningKeyFile == "" || project.KeyringFile == "" ||
			(project.CredentialFile != "" && project.EnrollmentTicketFile != "") ||
			project.AutoRenewIntervalSeconds < 0 || project.AutoRenewIntervalSeconds > maxAutoRenewIntervalSeconds {
			return ErrInput
		}
		p := *project
		leaseConfig := p.LeaseConfig
		leaseConfig.SigningPrivateHex, err = configSecret(resolve(p.SigningKeyFile))
		if err != nil {
			return err
		}
		leaseConfig.PlatformKeyring, err = readBounded(resolve(p.KeyringFile), false)
		if err != nil {
			return err
		}
		n.cloud.lease, err = chronos.OpenModelLease(client, filepath.Join(cfg.StateDir, "project-lease"), leaseConfig)
		if err != nil {
			return err
		}
		if p.CredentialFile != "" {
			p.CredentialFile = resolve(p.CredentialFile)
		}
		if p.EnrollmentTicketFile != "" {
			p.EnrollmentTicketFile = resolve(p.EnrollmentTicketFile)
		}
		if p.AutoRenewIntervalSeconds > 0 {
			n.cloud.renewInterval = time.Duration(p.AutoRenewIntervalSeconds) * time.Second
		}
		n.cloud.project = p
	}
	return nil
}

func (n *Node) hasAutoLeaseRenew() bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	return !n.closed && n.cloud.lease != nil && n.cloud.renewInterval > 0 && !n.cloud.leaseRevoked
}

// stepAutoLeaseRenew executes one serialized lease-window check and, if the
// lease is within its renewal window or offline-expired, attempts online
// renewal. It returns false when the background loop must stop fail-closed
// (node closed or grant definitively revoked/unauthorized).
func (n *Node) stepAutoLeaseRenew(ctx context.Context) bool {
	if ctx.Err() != nil {
		return false
	}
	n.mu.Lock()
	defer n.mu.Unlock()
	c := &n.cloud
	if n.closed || c.lease == nil || c.renewInterval <= 0 || c.leaseRevoked {
		return false
	}
	now := c.now()
	status, err := c.lease.Check(c.project.Model, now)
	switch {
	case err == nil && !status.RenewalDue:
		return true
	case err == nil && status.RenewalDue, isNativeErrCode(err, -403):
		_, rerr := c.lease.Renew(ctx, c.project.Model, now)
		if isRevokedRenewErr(rerr) {
			c.leaseRevoked = true
			return false
		}
		return true
	case isNativeErrCode(err, -404):
		return true
	default:
		return false
	}
}

func (n *Node) runAutoLeaseRenew(ctx context.Context) {
	n.mu.Lock()
	interval := n.cloud.renewInterval
	n.mu.Unlock()
	if interval <= 0 {
		return
	}
	if !n.stepAutoLeaseRenew(ctx) {
		return
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			if !n.stepAutoLeaseRenew(ctx) {
				return
			}
		}
	}
}

func (n *Node) handleCloud(ctx context.Context, request Request) (any, error) {
	c := &n.cloud
	switch request.Op {
	case "sync_push":
		if c.space != nil && request.VersionID == "" && n.reloadErr == nil {
			return c.space.Push(ctx, c.local, c.now())
		}
	case "sync_pull":
		if c.space != nil {
			result, err := c.space.Pull(ctx, c.local, request.VersionID, c.issuer)
			if err != nil {
				return nil, err
			}
			_, n.reloadErr = n.runtime.OpenState(n.directory, false)
			return result, n.reloadErr
		}
	case "sync_delete":
		if c.space != nil && request.VersionID != "" {
			return c.space.Delete(ctx, request.VersionID)
		}
	case "lease_activate":
		if c.lease != nil && request.VersionID == "" {
			p := c.project
			a := chronos.Admission{SDKVersion: p.SDKVersion, Platform: p.Platform, AppID: p.AppID}
			var err error
			switch {
			case p.CredentialFile != "":
				a.ProjectCredential, err = configSecret(p.CredentialFile)
			case p.EnrollmentTicketFile != "":
				a.EnrollmentTicket, err = readBounded(p.EnrollmentTicketFile, true)
				defer clear(a.EnrollmentTicket)
			}
			if err != nil {
				return nil, err
			}
			st, err := c.lease.Activate(ctx, p.Model, a, c.now())
			if err == nil {
				c.leaseRevoked = false
			}
			return st, err
		}
	case "lease_check":
		if c.lease != nil && request.VersionID == "" {
			return c.lease.Check(c.project.Model, c.now())
		}
	case "lease_renew":
		if c.lease != nil && request.VersionID == "" {
			st, err := c.lease.Renew(ctx, c.project.Model, c.now())
			if isRevokedRenewErr(err) {
				c.leaseRevoked = true
			}
			return st, err
		}
	}
	return nil, ErrInput
}
