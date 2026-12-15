// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#include <stdint.h>
*/
import "C"

import (
	"runtime/cgo"
	"unsafe"
)

// LearnReembedCallbackV2 computes (e0, hm) embeddings for a bounded batch of Plane A1 records.
type LearnReembedCallbackV2 func(oids, sources, topics, texts []string, dVec int, e0Out, hmOut []float32) int32

//export chronosGoReembedCallbackV2
func chronosGoReembedCallbackV2(
	userCtx unsafe.Pointer,
	count C.int32_t,
	oidsP **C.char,
	srcsP **C.char,
	topsP **C.char,
	txtsP **C.char,
	dVec C.int32_t,
	e0Out *C.float,
	hmOut *C.float,
) C.int32_t {
	if userCtx == nil || count <= 0 || dVec <= 0 {
		return -22
	}
	h := *(*cgo.Handle)(userCtx)
	cb, ok := h.Value().(LearnReembedCallbackV2)
	if !ok || cb == nil {
		return -22
	}
	n := int(count)
	d := int(dVec)
	oidsRaw := unsafe.Slice(oidsP, n)
	srcsRaw := unsafe.Slice(srcsP, n)
	topsRaw := unsafe.Slice(topsP, n)
	txtsRaw := unsafe.Slice(txtsP, n)
	oids := make([]string, n)
	srcs := make([]string, n)
	tops := make([]string, n)
	txts := make([]string, n)
	for i := 0; i < n; i++ {
		if oidsRaw[i] != nil {
			oids[i] = C.GoString(oidsRaw[i])
		}
		if srcsRaw[i] != nil {
			srcs[i] = C.GoString(srcsRaw[i])
		}
		if topsRaw[i] != nil {
			tops[i] = C.GoString(topsRaw[i])
		}
		if txtsRaw[i] != nil {
			txts[i] = C.GoString(txtsRaw[i])
		}
	}
	e0Slice := unsafe.Slice((*float32)(unsafe.Pointer(e0Out)), n*d)
	hmSlice := unsafe.Slice((*float32)(unsafe.Pointer(hmOut)), n*d)
	return C.int32_t(cb(oids, srcs, tops, txts, d, e0Slice, hmSlice))
}
