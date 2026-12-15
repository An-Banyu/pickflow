//go:build !windows

package account

import "errors"

// DefaultProtector 在非 Windows 平台上未注入加密密钥（如 Android Keystore 的 PAN_ENGINE_KEY）时直接拒绝明文落盘。
func DefaultProtector() Protector { return failProtector{} }

type failProtector struct{}

var errNoProtector = errors.New("当前平台未配置账号加密后端，拒绝明文落盘")

func (failProtector) Protect([]byte) ([]byte, error)   { return nil, errNoProtector }
func (failProtector) Unprotect([]byte) ([]byte, error) { return nil, errNoProtector }
