// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"time"
)

const (
	controlLimit = 256 << 10
	spaceLimit   = 512 << 20
)

var (
	ErrCloudUnavailable = errors.New("Chronos Cloud transport unavailable")
	hexDigest           = regexp.MustCompile(`^[0-9a-f]{64}$`)
	tokenValue          = regexp.MustCompile(`^[A-Za-z0-9_-]{16,256}$`)
	opaqueID            = regexp.MustCompile(`^[a-z]{3}_[a-z0-9]{20,32}$`)
	lineageID           = regexp.MustCompile(`^[A-Za-z0-9._:-]{1,95}$`)
)

// Cloud supplies HTTP transport for the native space and project stores.
// Each operation supplies its own scoped authorization. Cloud has no cookies.
type Cloud struct {
	origin string
	client *http.Client
}

// NewCloud accepts a trusted HTTPS origin or an explicit HTTP loopback origin.
// Requests never follow redirects or use environment proxies.
func NewCloud(origin string) (*Cloud, error) {
	u, err := url.Parse(origin)
	if err != nil || u.Hostname() == "" || u.User != nil || u.Opaque != "" ||
		u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || u.RawPath != "" ||
		(u.Path != "" && u.Path != "/") {
		return nil, &NativeError{"cloud origin", -22}
	}
	if u.Scheme != "https" && (u.Scheme != "http" || (u.Hostname() != "127.0.0.1" && u.Hostname() != "::1")) {
		return nil, &NativeError{"cloud origin", -22}
	}
	transport := &http.Transport{
		DialContext:           (&net.Dialer{Timeout: 10 * time.Second}).DialContext,
		ForceAttemptHTTP2:     true,
		TLSHandshakeTimeout:   10 * time.Second,
		ResponseHeaderTimeout: 30 * time.Second,
		IdleConnTimeout:       30 * time.Second,
		DisableCompression:    true,
	}
	return &Cloud{origin: u.Scheme + "://" + u.Host, client: &http.Client{
		Transport: transport,
		Timeout:   2 * time.Minute,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}}, nil
}

// CloudError reports a service status without including response bodies,
// URLs or credential headers. Revoked reports an explicit server decision.
type CloudError struct {
	Status  int
	Revoked bool
}

func (e *CloudError) Error() string {
	return fmt.Sprintf("Chronos Cloud rejected request (%d)", e.Status)
}

func (c *Cloud) request(ctx context.Context, method, path string, headers http.Header, body io.Reader, bytes, limit int64) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, method, c.origin+path, body)
	if err != nil {
		return nil, &NativeError{"cloud request", -22}
	}
	req.Header = headers
	req.ContentLength = bytes
	resp, err := c.client.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, ErrCloudUnavailable
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		var problem struct {
			Code string `json:"code"`
		}
		_ = json.NewDecoder(io.LimitReader(resp.Body, 4096)).Decode(&problem)
		return nil, &CloudError{Status: resp.StatusCode, Revoked: resp.StatusCode == 403 && problem.Code == "revoked"}
	}
	if resp.ContentLength > limit {
		return nil, &NativeError{"cloud response budget", -28}
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, ErrCloudUnavailable
	}
	if int64(len(data)) > limit {
		return nil, &NativeError{"cloud response budget", -28}
	}
	return data, nil
}

func (c *Cloud) json(ctx context.Context, method, path string, headers http.Header, body []byte) ([]byte, error) {
	if len(body) != 0 {
		headers.Set("Content-Type", "application/json")
	}
	return c.request(ctx, method, path, headers, bytes.NewReader(body), int64(len(body)), controlLimit)
}
