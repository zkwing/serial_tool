#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
串口日志查看器 v9-fix2
author: your_name
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import ttkbootstrap as tb
from ttkbootstrap.constants import *
import threading, serial, serial.tools.list_ports, queue, struct, crcmod, time

crc8  = crcmod.predefined.mkPredefinedCrcFun('crc-8')
crc16 = crcmod.predefined.mkPredefinedCrcFun('crc16')
def checksum8(b):  return sum(b) & 0xFF
def checksum16(b): return sum(b) & 0xFFFF
def bytes_from_hex(s: str) -> bytes:
    return bytes.fromhex(s.replace(" ", ""))

# ----------------------------------------------------------
class StrFilterParser:
    def __init__(self, filter_str: str, after_len: int):
        self.filter = filter_str
        self.after_len = after_len
    def find(self, line: str):
        idx = line.find(self.filter)
        return line[idx: idx + len(self.filter) + self.after_len] if idx != -1 else None

class FrameParser:
    def __init__(self, segments):
        self.segments = segments
        self.buf = bytearray()

    def put(self, data: bytes):
        self.buf.extend(data)

    def frames(self):
        while True:
            head_seg = next(s for s in self.segments if s["type"] == "head")
            head_bytes = bytes_from_hex(head_seg["value"])
            idx = 0
            while idx <= len(self.buf) - len(head_bytes):
                if self.buf[idx:idx+len(head_bytes)] == head_bytes:
                    break
                idx += 1
            else:
                break
            self.buf = self.buf[idx:]
            # 计算总长度
            total = 0
            for seg in self.segments:
                if seg["len"] == -1:
                    break
                total += seg["len"]
            else:
                if len(self.buf) < total:
                    break
                frame = self.buf[:total]
                self.buf = self.buf[total:]
                yield self.parse_frame(frame)

    def parse_frame(self, frame):
        pos = 0
        result = {"ts": time.strftime("%H:%M:%S"), "fields": []}
        for seg in self.segments:
            if pos >= len(frame):
                break
            slen = seg["len"] if seg["len"] > 0 else len(frame) - pos
            raw = frame[pos:pos+slen]
            val = None
            if seg["type"] == "data":
                fmt = seg.get("fmt", "hex")
                endian = seg.get("endian", "little")
                if fmt == "uint8":
                    val = list(raw)
                elif fmt == "uint16":
                    val = [int.from_bytes(raw[i:i+2], endian) for i in range(0, len(raw), 2)]
                elif fmt == "uint32":
                    val = [int.from_bytes(raw[i:i+4], endian) for i in range(0, len(raw), 4)]
                elif fmt == "int8":
                    val = list(struct.unpack(f"<{len(raw)}b", raw))
                elif fmt == "int16":
                    val = list(struct.unpack(f"<{len(raw)//2}h", raw))
                elif fmt == "int32":
                    val = list(struct.unpack(f"<{len(raw)//4}i", raw))
                elif fmt == "float":
                    val = list(struct.unpack(f"<{len(raw)//4}f", raw))
                else:
                    val = raw.hex(" ").upper()
            elif seg["type"] == "crc":
                start = seg["start"] if seg["start"] >= 0 else len(frame) + seg["start"]
                end   = seg["end"] if seg["end"] >= 0 else len(frame) + seg["end"]
                payload = frame[start:end]
                algo = seg["algo"]
                if algo == "crc8":
                    expect = crc8(payload)
                elif algo == "crc16":
                    expect = crc16(payload)
                elif algo == "sum8":
                    expect = sum(payload) & 0xFF
                elif algo == "sum16":
                    expect = sum(payload) & 0xFFFF
                else:
                    expect = 0
                val = f"{raw.hex().upper()} (calc={expect:02X})"
            else:
                val = raw.hex(" ").upper()
            result["fields"].append({"name": seg["type"], "value": val})
            pos += slen
        return result

# ----------------------------------------------------------
class SerialViewer(tb.Window):
    def __init__(self):
        super().__init__(title="串口日志查看器 v9-fix2", themename="superhero", minsize=(1400, 900))
        self.serial = None
        self.serial_thread = None
        self.rx_flag = threading.Event()
        self.rx_queue = queue.Queue()
        self.gui_queue = queue.Queue()
        self.raw_mode   = tk.StringVar(value="hex")
        self.raw_addr   = 0
        self.line_width = 80

        self.var_port   = tk.StringVar()
        self.var_baud   = tk.StringVar(value="230400")
        self.var_datab  = tk.StringVar(value="8 Bits")
        self.var_parity = tk.StringVar(value="None")
        self.var_stopb  = tk.StringVar(value="1 Bit")

        self._build_ui()
        self.after(10, self.poll_gui_queue)

    # ---------------- UI ----------------
    def _build_ui(self):
        self._build_top()
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=1, padx=10, pady=10)
        self.raw_tab = self._add_raw_tab()
        self._build_bottom_buttons()

    def _build_top(self):
        frm = ttk.Frame(self)
        frm.pack(fill="x", padx=10, pady=5)
        ttk.Label(frm, text="端口:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_port, width=12, state="readonly",
                     values=[p.device for p in serial.tools.list_ports.comports()]).pack(side="left", padx=2)
        ttk.Label(frm, text="波特率:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_baud, width=10, state="readonly",
                     values=[9600,19200,38400,57600,115200,230400]).pack(side="left", padx=2)
        self.btn_toggle = ttk.Button(frm, text="🔌 打开串口", command=self.toggle_serial, bootstyle="success")
        self.btn_toggle.pack(side="left", padx=10)

    def _build_bottom_buttons(self):
        frm = ttk.Frame(self)
        frm.pack(fill="x", padx=10, pady=5)
        ttk.Button(frm, text="➕ 字符串过滤 Tab", command=self.new_str_tab, bootstyle="primary").pack(side="left", padx=5)
        ttk.Button(frm, text="➕ HEX 帧解析 Tab", command=self.new_hex_tab, bootstyle="info").pack(side="left", padx=5)

    def _add_raw_tab(self):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Raw")
        bar = ttk.Frame(tab)
        bar.pack(fill="x", padx=5, pady=2)
        ttk.Button(bar, text="💾 保存", command=lambda: self.save_tab(tab)).pack(side="left", padx=2)
        ttk.Button(bar, text="🗑️ 清空", command=lambda: self.clear_tab(tab)).pack(side="left", padx=2)
        ttk.Label(bar, text="显示模式:").pack(side="left", padx=5)
        ttk.Combobox(bar, textvariable=self.raw_mode, values=["hex", "str", "mix"], width=6, state="readonly").pack(side="left")
        txt = tk.Text(tab, wrap="none", state="disabled", font=("Consolas", 11))
        vbar = ttk.Scrollbar(tab, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=vbar.set)
        txt.pack(side="left", fill="both", expand=1)
        vbar.pack(side="right", fill="y")
        txt.config(height=25)
        tab._text = txt
        tab._type = "raw"
        return tab

    # ---------------- 十六进制格式化 ----------------
    def format_hex_line(self, data: bytes, addr: int) -> str:
        hex_part = data.hex(" ").upper().ljust(16 * 3)
        ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in data).ljust(16)
        return f"{addr:08X}  {hex_part}  {ascii_part}"

    def update_raw_tab(self, data: bytes):
        txt = self.raw_tab._text
        mode = self.raw_mode.get()
        txt.configure(state="normal")
        if mode == "hex":
            for i in range(0, len(data), 16):
                line_data = data[i:i+16]
                line_str = self.format_hex_line(line_data, self.raw_addr)
                txt.insert("end", line_str + "\n")
                self.raw_addr += len(line_data)
        elif mode == "str":
            for i in range(0, len(data), self.line_width):
                txt.insert("end", data[i:i+self.line_width].decode(errors="ignore") + "\n")
        else:  # mix
            for i in range(0, len(data), 16):
                hex_part = data[i:i+16].hex(" ").upper()
                ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in data[i:i+16])
                txt.insert("end", f"{self.raw_addr:04X}  {hex_part.ljust(48)}  {ascii_part}\n")
                self.raw_addr += len(data[i:i+16])
        txt.configure(state="disabled")
        txt.see("end")

    # ---------------- 字符串过滤向导 ----------------
    def new_str_tab(self):
        top = tb.Toplevel(self)
        top.title("新建字符串过滤 Tab")
        top.transient(self)
        top.grab_set()
        frm = ttk.Frame(top, padding=10)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Tab 名称:").grid(row=0, column=0, sticky="e")
        ent_name = ttk.Entry(frm)
        ent_name.insert(0, "StringFilter")
        ent_name.grid(row=0, column=1, sticky="ew")
        ttk.Label(frm, text="过滤字符:").grid(row=1, column=0, sticky="e")
        ent_filter = ttk.Entry(frm)
        ent_filter.insert(0, "ERROR")
        ent_filter.grid(row=1, column=1, sticky="ew")
        ttk.Label(frm, text="后续长度:").grid(row=2, column=0, sticky="e")
        ent_len = ttk.Spinbox(frm, from_=1, to=9999)
        ent_len.set(120)
        ent_len.grid(row=2, column=1, sticky="ew")
        frm.columnconfigure(1, weight=1)
        def ok():
            name = ent_name.get().strip()
            filt = ent_filter.get().strip()
            length = int(ent_len.get())
            if not name or not filt:
                messagebox.showwarning("提示", "名称和过滤字符不能为空")
                return
            tab = self._add_tab(name)
            tab._type = "str"
            tab._filter = StrFilterParser(filt, length)
            top.destroy()
        ttk.Button(frm, text="确定", command=ok, bootstyle="success").grid(row=3, column=0, columnspan=2, pady=10)

    # ---------------- HEX 向导 ----------------
    def new_hex_tab(self):
        cfg = self.ask_hex_wizard()
        if cfg:
            name = cfg["name"]
            tab = self._add_tab(name)
            tab._type = "hex"
            tab._cfg = cfg
            tab._parser = FrameParser(cfg["segments"])

    def ask_hex_wizard(self):
        top = tb.Toplevel(self)
        top.title("拖放式 HEX 帧向导")
        top.transient(self)
        top.grab_set()
        top.geometry("600x600")
        frm = ttk.Frame(top, padding=10)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Tab 名称:").pack(anchor="w")
        ent_name = ttk.Entry(frm)
        ent_name.insert(0, "HexFrame")
        ent_name.pack(fill="x", pady=2)

        listbox = tk.Listbox(frm, height=10)
        listbox.pack(fill="both", expand=True, pady=5)

        def add_segment(t):
            dlg = {
                "head": ("帧头 HEX", "AA 55", 4),
                "tail": ("帧尾 HEX", "29", 1),
                "len":  ("长度字段字节", 1),
                "data": ("数据字节", -1),
                "crc":  ("校验字节", 1)
            }[t]
            val = simpledialog.askstring("添加段", dlg[0], initialvalue=dlg[1] if len(dlg) > 2 else "")
            if val is None:
                return
            if t == "len":
                seg = {"type": "len", "len": int(val), "endian": "little"}
            elif t == "data":
                fmt = simpledialog.askstring("数据格式", "hex/uint8/uint16/uint32/int8/int32/float", initialvalue="hex")
                seg = {"type": "data", "len": int(val), "fmt": fmt, "endian": "little"}
            elif t == "crc":
                algo = simpledialog.askstring("校验算法", "crc8/crc16/sum8/sum16", initialvalue="crc8")
                start = simpledialog.askinteger("校验起始", "负值=末尾", initialvalue=-3)
                end   = simpledialog.askinteger("校验结束", "负值=末尾", initialvalue=-1)
                seg = {"type": "crc", "len": int(val), "algo": algo, "start": start, "end": end}
            else:
                seg = {"type": t, "value": val, "len": dlg[2] if len(dlg) > 2 else 1}
            listbox.insert("end", str(seg))
        btn_f = ttk.Frame(frm)
        btn_f.pack(pady=5)
        for t in ["head", "len", "data", "crc", "tail"]:
            ttk.Button(btn_f, text=f"添加 {t}", command=lambda t=t: add_segment(t)).pack(side="left", padx=2)

        def ok():
            name = ent_name.get().strip()
            segments = [eval(listbox.get(i)) for i in range(listbox.size())]
            if not name or not segments:
                messagebox.showwarning("提示", "名称或段不能为空")
                return
            top.destroy()
            return {"name": name, "segments": segments}
        ttk.Button(frm, text="确定创建", command=lambda: top.destroy() or ok(), bootstyle="success").pack(pady=10)
        top.wait_window()
        return ok() if not top.winfo_exists() else None

    def _add_tab(self, name):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text=name)
        bar = ttk.Frame(tab)
        bar.pack(fill="x", padx=5, pady=2)
        ttk.Button(bar, text="💾 保存", command=lambda: self.save_tab(tab)).pack(side="left", padx=2)
        ttk.Button(bar, text="🗑️ 清空", command=lambda: self.clear_tab(tab)).pack(side="left", padx=2)
        txt = tk.Text(tab, wrap="none", state="disabled", font=("Consolas", 11))
        vbar = ttk.Scrollbar(tab, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=vbar.set)
        txt.pack(side="left", fill="both", expand=1)
        vbar.pack(side="right", fill="y")
        txt.config(height=25)
        tab._text = txt
        tab._type = None
        return tab

    # ---------------- 串口 ----------------
    def toggle_serial(self):
        if self.serial and self.serial.is_open:
            self.close_serial()
        else:
            self.open_serial()

    def open_serial(self):
        try:
            datab = int(self.var_datab.get().split()[0])
            parity = {"None":"N","Even":"E","Odd":"O","Mark":"M","Space":"S"}[self.var_parity.get()]
            stopb = float(self.var_stopb.get().split()[0])
            self.serial = serial.Serial(
                port=self.var_port.get(),
                baudrate=int(self.var_baud.get()),
                bytesize=datab,
                parity=parity,
                stopbits=stopb,
                timeout=0.1
            )
        except Exception as e:
            messagebox.showerror("串口错误", str(e))
            return
        self.btn_toggle.config(text="关闭串口", bootstyle="danger")
        self.rx_flag.clear()
        threading.Thread(target=self.rx_loop, daemon=True).start()

    def close_serial(self):
        self.rx_flag.set()
        if self.serial and self.serial.is_open:
            self.serial.close()
        self.btn_toggle.config(text="🔌 打开串口", bootstyle="success")

    def rx_loop(self):
        while not self.rx_flag.is_set():
            try:
                data = self.serial.read(128)
                if data:
                    self.rx_queue.put(data)
            except Exception:
                pass

    def poll_gui_queue(self):
        while True:
            try:
                data = self.rx_queue.get_nowait()
            except queue.Empty:
                break
            self.update_raw_tab(data)
            for tab_id in self.nb.tabs():
                tab = self.nametowidget(tab_id)
                if tab._type == "str":
                    self.handle_str_tab(tab, data)
                elif tab._type == "hex":
                    self.handle_hex_tab(tab, data)
        self.after(10, self.poll_gui_queue)

    def handle_str_tab(self, tab, data):
        txt = data.decode(errors="ignore")
        lines = [txt[i:i+self.line_width] for i in range(0, len(txt), self.line_width)]
        for line in lines:
            hit = tab._filter.find(line)
            if hit:
                self.write_to_tab(tab, hit)

    def handle_hex_tab(self, tab, data):
        tab._parser.put(data)
        for frame in tab._parser.frames():
            txt = tab._text
            txt.configure(state="normal")
            txt.insert("end", f"[{frame['ts']}] 帧解析\n")
            for fld in frame["fields"]:
                txt.insert("end", f"  {fld['name']:8s}: {fld['value']}\n")
            txt.configure(state="disabled")
            txt.see("end")

    def write_to_tab(self, tab, text):
        txt = tab._text
        txt.configure(state="normal")
        txt.insert("end", text + "\n")
        txt.configure(state="disabled")
        txt.see("end")

    def save_tab(self, tab):
        log = tab._text.get("1.0", "end-1c")
        if not log.strip():
            return
        path = filedialog.asksaveasfilename(defaultextension=".log", filetypes=[("Log", "*.log")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(log)

    def clear_tab(self, tab):
        tab._text.configure(state="normal")
        tab._text.delete("1.0", "end")
        tab._text.configure(state="disabled")

# ----------------------------------------------------------
if __name__ == "__main__":
    SerialViewer().mainloop()