//go:build !windows

package account

import (
	"path/filepath"
	"testing"
)

func TestDefaultProtectorFailsClosedOnNonWindows(t *testing.T) {
	p := DefaultProtector()
	if _, err := p.Protect([]byte("secret")); err == nil {
		t.Fatal("非 Windows 默认保护器未注入密钥时必须拒绝加密")
	}
	if _, err := p.Unprotect([]byte("secret")); err == nil {
		t.Fatal("非 Windows 默认保护器未注入密钥时必须拒绝解密")
	}
	path := filepath.Join(t.TempDir(), "accounts.dat")
	s, err := Open(path, nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := s.Put(Account{Provider: "baidu", UID: "1", Token: "secret-token"}); err == nil {
		t.Fatal("未注入保护器时写入账号必须失败，不得明文落盘")
	}
}
