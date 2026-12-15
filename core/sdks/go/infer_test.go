// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import "testing"

func TestInferABIAndFailClosedValidation(t *testing.T) {
	if got := InferABIVersion(); got != 1 {
		t.Fatalf("expected InferABIVersion=1, got %d", got)
	}
	if got := InferDefaultColockMode(); got != InferColockCompat {
		t.Fatalf("expected default unlocked COMPAT=0, got %d", got)
	}
	hw := InferHardwareFamily()
	if hw == "" || hw == "unknown" {
		t.Fatalf("unexpected hardware family %q", hw)
	}

	if _, err := NewInferSession(InferConfig{}); err == nil {
		t.Fatalf("expected empty model path to fail closed")
	}
	if _, err := NewInferSession(InferConfig{ModelPath: "/nonexistent/chronos_w2_missing.safetensors"}); err == nil {
		t.Fatalf("expected missing model path to fail closed")
	}
}
