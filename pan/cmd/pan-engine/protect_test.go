package main

import (
	"bytes"
	"os"
	"strings"
	"testing"
)

func TestKeyProtectorFromEnv(t *testing.T) {
	t.Setenv("PAN_ENGINE_KEY", "")
	p, err := keyProtectorFromEnv()
	if err != nil || p != nil {
		t.Fatalf("未设置 PAN_ENGINE_KEY 时应返回 (nil, nil)：%v %v", p, err)
	}

	t.Setenv("PAN_ENGINE_KEY", "not-hex")
	if _, err := keyProtectorFromEnv(); err == nil {
		t.Fatal("非法格式的 PAN_ENGINE_KEY 应该报错")
	}

	t.Setenv("PAN_ENGINE_KEY", "00112233445566778899aabbccddeeff")
	if _, err := keyProtectorFromEnv(); err == nil {
		t.Fatal("长度不足 32 字节的 PAN_ENGINE_KEY 应该报错")
	}

	validKey := strings.Repeat("ab", 32)
	t.Setenv("PAN_ENGINE_KEY", validKey)
	p, err = keyProtectorFromEnv()
	if err != nil || p == nil {
		t.Fatalf("合法 PAN_ENGINE_KEY 应该创建成功：%v", err)
	}
	if got := os.Getenv("PAN_ENGINE_KEY"); got != "" {
		t.Fatalf("读取密钥后应清除环境变量，实际：%q", got)
	}

	plain := []byte(`{"provider":"baidu","token":"secret"}`)
	enc, err := p.Protect(plain)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(enc, []byte("secret")) {
		t.Fatal("密文中不应包含明文")
	}
	got, err := p.Unprotect(enc)
	if err != nil || !bytes.Equal(got, plain) {
		t.Fatalf("解密还原失败：%v %q", err, got)
	}

	enc[len(enc)-1] ^= 0xff
	if _, err := p.Unprotect(enc); err == nil {
		t.Fatal("篡改后的密文应该拒绝解密")
	}
	if _, err := p.Unprotect([]byte("short")); err == nil {
		t.Fatal("过短密文应该报错")
	}
}
