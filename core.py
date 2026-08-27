import json
import hashlib
import hmac
import time
import socket
import base64
from random import randint
import requests

GATEWAY = "http://10.87.255.2"
AC_ID = "1"
timeout = 3


class _xstr(str):
    "带附件的字符串"

    def __new__(cls, value, more=None):
        obj = super().__new__(cls, value)
        obj.more = more
        return obj

    def __lshift__(self, more):
        self.more = more
        return self


class _xstr_factory:
    "附件字符串创建器"

    def __mul__(self, string):
        return _xstr(string)


xstr = _xstr_factory()


def _get_ip():
    """获取本机连接网关的出口 IP"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.87.255.2", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return ""


def _callback():
    """生成随机 JSONP callback 名"""
    return f"jQuery{randint(10**19, 10**20-1)}_{int(time.time()*1000)}"


def _parse_jsonp(text):
    """从 JSONP 响应中提取 JSON 对象"""
    start = text.index("(") + 1
    end = text.rindex(")")
    return json.loads(text[start:end])


def _xencode(text, key):
    """深澜 SRBX1 加密（xEncode + 自定义 base64）"""

    def sencode(a, b):
        c = len(a)
        v = []
        for i in range(0, c, 4):
            def cc(s, idx): return ord(s[idx]) if idx < len(s) else 0
            v.append(cc(a, i) | cc(a, i+1) << 8 | cc(a, i+2) << 16 | cc(a, i+3) << 24)
        if b:
            v.append(c)
        return v

    def lencode(a, b):
        d = len(a)
        c = (d - 1) << 2
        if b:
            m = a[-1]
            if m < c - 3 or m > c:
                return ""
            c = m
        # 每个 uint32 展开成 4 字节字符串后拼接
        chars = []
        for i in range(d):
            chars.append(chr(a[i] & 0xff))
            chars.append(chr((a[i] >> 8) & 0xff))
            chars.append(chr((a[i] >> 16) & 0xff))
            chars.append(chr((a[i] >> 24) & 0xff))
        result = "".join(chars)
        return result[:c] if b else result

    def xcode(a, b):
        n = len(a) - 1
        if n < 1:
            return a
        q = int(6 + 52 / (n + 1))
        z = a[n]
        M = 0xFFFFFFFF
        d = 0
        while q > 0:
            d = (d + 0x9E3779B9) & M
            e = (d >> 2) & 3
            for p in range(n):
                y = a[p + 1]
                m = (z >> 5) ^ ((y << 2) & M)
                m += (y >> 3) ^ ((z << 4) & M) ^ (d ^ y)
                m += b[p & 3 ^ e] ^ z
                z = a[p] = (a[p] + m) & M
            p = n  # JS for 循环结束后 p == n
            y = a[0]
            m = (z >> 5) ^ ((y << 2) & M)
            m += (y >> 3) ^ ((z << 4) & M) ^ (d ^ y)
            m += b[p & 3 ^ e] ^ z
            z = a[n] = (a[n] + m) & M
            q -= 1
        return a

    custom_b64 = "LVoJPiCN2R8G90yg+hmFHuacZ1OWMnrsSTXkYpUq/3dlbfKwv6xztjI7DeBE45QA"
    std_b64    = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    trans = str.maketrans(std_b64, custom_b64)

    pwd = sencode(key, False)
    msg = sencode(text, True)
    if not msg:
        msg = [0]
    msg = xcode(msg, pwd)
    raw = lencode(msg, False)
    b64 = base64.b64encode(raw.encode('latin-1')).decode()
    return b64.translate(trans)


def getstate():
    """查询当前登录状态"""
    session = requests.Session()
    session.trust_env = False
    ip = _get_ip()
    cb = _callback()
    ts = int(time.time() * 1000)
    try:
        resp = session.get(
            f"{GATEWAY}/cgi-bin/rad_user_info",
            params={"callback": cb, "ip": ip, "_": ts},
            timeout=timeout,
            headers={"Accept-Encoding": ""},
        )
        resp.encoding = "utf-8"
        data = _parse_jsonp(resp.text)
    except:
        return "NetworkError"
    if data.get("error") == "ok":
        return "Connected"
    else:
        return "Login"


def login(acc, pswd):
    """进行登录操作（先获取 challenge，再登录）"""
    session = requests.Session()
    session.trust_env = False
    ip = _get_ip()

    # 步骤1：获取 challenge
    cb = _callback()
    ts = int(time.time() * 1000)
    try:
        resp = session.get(
            f"{GATEWAY}/cgi-bin/get_challenge",
            params={"callback": cb, "username": acc, "ip": ip, "_": ts},
            timeout=timeout,
            headers={"Accept-Encoding": ""},
        )
        resp.encoding = "utf-8"
        data = _parse_jsonp(resp.text)
    except:
        return xstr * "Fail" << "网络连接失败"
    if data.get("res") != "ok":
        return xstr * "Fail" << data.get("error_msg") or data.get("error", "获取 challenge 失败")
    challenge = data["challenge"]

    # 步骤2：计算加密参数
    hmd5 = hmac.new(challenge.encode(), pswd.encode(), hashlib.md5).hexdigest()
    md5_pswd = "{MD5}" + hmd5
    info_plain = json.dumps(
        {"username": acc, "password": pswd, "ip": ip, "acid": AC_ID, "enc_ver": "srun_bx1"},
        separators=(",", ":"),
    )
    info = "{SRBX1}" + _xencode(info_plain, challenge)
    chksum_str = (
        challenge + acc +
        challenge + hmd5 +
        challenge + AC_ID +
        challenge + ip +
        challenge + "200" +
        challenge + "1" +
        challenge + info
    )
    chksum = hashlib.sha1(chksum_str.encode()).hexdigest()

    # 步骤3：发起登录请求
    cb = _callback()
    ts = int(time.time() * 1000)
    try:
        resp = session.get(
            f"{GATEWAY}/cgi-bin/srun_portal",
            params={
                "callback": cb,
                "action": "login",
                "username": acc,
                "password": md5_pswd,
                "os": "Windows 10",
                "name": "Windows",
                "nas_ip": "",
                "double_stack": "0",
                "chksum": chksum,
                "info": info,
                "ac_id": AC_ID,
                "ip": ip,
                "n": "200",
                "type": "1",
                "client_type": "1",
                "captchaVal": "",
                "ap_id": "",
                "ap_ip": "",
                "mac": "",
                "_": ts,
            },
            timeout=timeout,
            headers={"Accept-Encoding": ""},
        )
        resp.encoding = "utf-8"
        result = _parse_jsonp(resp.text)
    except:
        return xstr * "Fail" << "网络连接失败"
    if result.get("error") == "ok":
        return "Success"
    else:
        return xstr * "Fail" << result.get("error", "登录失败")


def logout():
    """进行退出操作"""
    session = requests.Session()
    session.trust_env = False
    ip = _get_ip()

    # 先获取当前登录用户名
    cb = _callback()
    ts = int(time.time() * 1000)
    try:
        resp = session.get(
            f"{GATEWAY}/cgi-bin/rad_user_info",
            params={"callback": cb, "ip": ip, "_": ts},
            timeout=timeout,
            headers={"Accept-Encoding": ""},
        )
        resp.encoding = "utf-8"
        data = _parse_jsonp(resp.text)
        username = data.get("user_name", "")
    except:
        return xstr * "Fail" << "网络连接失败"

    # 发起退出请求
    t = str(int(time.time()))
    unbind = "1"
    sign = hashlib.sha1((t + username + ip + unbind + t).encode()).hexdigest()
    cb = _callback()
    ts = int(time.time() * 1000)
    try:
        resp = session.get(
            f"{GATEWAY}/cgi-bin/rad_user_dm",
            params={
                "callback": cb,
                "ip": ip,
                "username": username,
                "time": t,
                "unbind": unbind,
                "sign": sign,
                "_": ts,
            },
            timeout=timeout,
            headers={"Accept-Encoding": ""},
        )
        resp.encoding = "utf-8"
        result = _parse_jsonp(resp.text)
    except:
        return xstr * "Fail" << "网络连接失败"
    if result.get("res") == "ok":
        return "Success"
    else:
        return xstr * "Fail" << result.get("error", "退出失败")
