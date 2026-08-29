"""舊版 .doc 結構診斷。

用法（在專案根目錄）：
    python tools/doc_probe.py "D:\\path\\to\\file.docx"

只印出檔案結構與各種解析路徑的成效，**不會印出文件內容**，
所以可以安全地把輸出貼給別人協助診斷。
"""

import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def preview(txt, n=60):
    """只顯示前幾個字，用來確認解碼正確與否，不揭露完整內容。"""
    t = " ".join(str(txt or "").split())
    return t[:n] + ("…" if len(t) > n else "")


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：python tools/doc_probe.py <檔案路徑>")
        return 1
    path = sys.argv[1]
    if not os.path.exists(path):
        print("找不到檔案：%s" % path)
        return 1

    print("檔案：%s" % os.path.basename(path))
    print("大小：%d bytes" % os.path.getsize(path))
    with open(path, "rb") as f:
        head = f.read(8)
    print("開頭：%s" % head.hex())

    from core.transcript import sniff_format
    print("判定格式：%s" % sniff_format(path))
    print()

    try:
        import olefile
    except ImportError:
        print("[NG] 未安裝 olefile，請執行：pip install olefile")
        return 1

    if not olefile.isOleFile(path):
        print("[NG] 不是 OLE 複合文件")
        return 1

    with olefile.OleFileIO(path) as o:
        streams = ["/".join(s) for s in o.listdir()]
        print("OLE 串流：%s" % ", ".join(streams))
        if "WordDocument" not in streams:
            from core.transcript import detect_protection
            kind = detect_protection(path)
            if kind == "irm":
                print("[NG] 這份文件受公司 IRM 權限保護，內容已加密。"
                      "請用 Word 另存為純文字 .txt 後再上傳。")
            elif kind == "password":
                print("[NG] 這份文件有密碼保護。請用 Word 開啟後另存未加密版本。")
            else:
                print("[NG] 沒有 WordDocument 串流 —— 這可能不是 Word 文件")
            return 1
        data = o.openstream("WordDocument").read()
        tables = {}
        for name in ("0Table", "1Table"):
            if name in streams:
                tables[name] = o.openstream(name).read()

    print("WordDocument 大小：%d bytes" % len(data))

    wIdent = struct.unpack_from("<H", data, 0)[0]
    nFib = struct.unpack_from("<H", data, 2)[0]
    flags = struct.unpack_from("<H", data, 0x0A)[0]
    f_complex = (flags >> 2) & 1
    which_tbl = (flags >> 9) & 1
    print("wIdent=0x%04X  nFib=%d  flags=0x%04X" % (wIdent, nFib, flags))
    print("fComplex=%d（1 表示文字分散在 piece table）" % f_complex)
    print("使用的表格串流：%sTable" % which_tbl)

    fc_min = struct.unpack_from("<I", data, 0x18)[0]
    fc_mac = struct.unpack_from("<I", data, 0x1C)[0]
    print("fcMin=%d fcMac=%d（連續文字區間）" % (fc_min, fc_mac))

    try:
        fc_clx = struct.unpack_from("<I", data, 0x01A2)[0]
        lcb_clx = struct.unpack_from("<I", data, 0x01A6)[0]
        print("fcClx=%d lcbClx=%d（piece table 位置）" % (fc_clx, lcb_clx))
    except struct.error:
        print("FIB 太短，讀不到 fcClx")

    print()
    print("--- 各解析路徑的成效 ---")
    from core.transcript import _extract_doc_ole, _extract_doc_word
    for name, fn in (("純 Python（olefile）", _extract_doc_ole),
                     ("Word COM", _extract_doc_word)):
        try:
            txt = fn(path)
        except Exception as e:                          # noqa: BLE001
            print("%-22s 例外：%s: %s" % (name, type(e).__name__, e))
            continue
        if not txt:
            print("%-22s 無結果" % name)
        else:
            lines = [l for l in txt.replace("\r", "\n").split("\n") if l.strip()]
            print("%-22s %d 字 / %d 行　首行：%s"
                  % (name, len(txt), len(lines), preview(lines[0] if lines else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
