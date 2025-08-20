#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
串口多 Tab 日志查看器 v3
- 可配置串口
- 多 Tab 过滤显示
- 每 Tab 独立：保存 / 清空 / 高亮关键字
- 一键取消高亮 / 全局关键字管理
- 使用 ttkbootstrap 美化 UI
author: your_name
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import ttkbootstrap as tb           # pip install ttkbootstrap
from ttkbootstrap.constants import *
import threading
import serial
import serial.tools.list_ports
import queue
import os

# ----------------------------------------------------------
# 全局样式与图标
# ----------------------------------------------------------
ICON_SAVE   = "💾"
ICON_CLEAR  = "🗑️"
ICON_HIGH   = "🔍"
ICON_CANCEL = "❌"
ICON_PLUS   = "➕"
ICON_OPEN   = "🔌"

# ----------------------------------------------------------
# 主程序
# ----------------------------------------------------------
class SerialViewer(tb.Window):
    def __init__(self):
        super().__init__(title="串口日志查看器 v3", themename="cosmo", minsize=(1100, 750))

        # ------------ 串口对象 ------------
        self.serial = None
        self.serial_thread = None
        self.rx_flag = threading.Event()

        # ------------ 变量 ------------
        self.var_port   = tk.StringVar()
        self.var_baud   = tk.StringVar(value="230400")
        self.var_datab  = tk.StringVar(value="8 Bits")
        self.var_parity = tk.StringVar(value="None")
        self.var_stopb  = tk.StringVar(value="1 Bit")

        # ------------ 布局 ------------
        self._create_widgets()
        self._bind_shortcuts()

        # 接收队列
        self.rx_queue = queue.Queue()
        self.after(100, self.poll_queue)

    # ------------------------------------------------------------------
    # 创建主界面
    # ------------------------------------------------------------------
    def _create_widgets(self):
        # 顶部配置区
        self._build_top_frame()
        # Notebook
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=1, padx=10, pady=(5,10))

        # 固定 Raw Tab
        self.raw_frame = self._add_tab("Raw")

        # 过滤 Tab 列表
        self.tabs = [self.raw_frame]

        # 新增过滤 Tab 区
        self._build_add_tab_frame()

    # ---------------- 顶部串口配置 ----------------
    def _build_top_frame(self):
        frm = ttk.Frame(self)
        frm.pack(fill="x", padx=10, pady=10)

        # 端口
        ttk.Label(frm, text="端口:").pack(side="left", padx=2)
        cb_port = ttk.Combobox(frm, textvariable=self.var_port, width=12, state="readonly",
                               values=[p.device for p in serial.tools.list_ports.comports()])
        cb_port.pack(side="left", padx=2)

        # 波特率
        ttk.Label(frm, text="波特率:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_baud, width=10, state="readonly",
                     values=[9600,19200,38400,57600,115200,230400]).pack(side="left", padx=2)

        # 数据位
        ttk.Label(frm, text="数据位:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_datab, width=8, state="readonly",
                     values=["5 Bits","6 Bits","7 Bits","8 Bits"]).pack(side="left", padx=2)

        # 校验
        ttk.Label(frm, text="校验:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_parity, width=8, state="readonly",
                     values=["None","Even","Odd","Mark","Space"]).pack(side="left", padx=2)

        # 停止位
        ttk.Label(frm, text="停止位:").pack(side="left", padx=2)
        ttk.Combobox(frm, textvariable=self.var_stopb, width=8, state="readonly",
                     values=["1 Bit","1.5 Bits","2 Bits"]).pack(side="left", padx=2)

        self.btn_toggle = ttk.Button(frm, text=f"{ICON_OPEN} 打开串口", command=self.toggle_serial, bootstyle="success")
        self.btn_toggle.pack(side="left", padx=10)

        # 全局高亮按钮
        ttk.Button(frm, text=f"{ICON_HIGH} 全局关键字", command=self.global_highlight, bootstyle="info-outline").pack(side="right", padx=5)

    # ---------------- 新增过滤 Tab 区 ----------------
    def _build_add_tab_frame(self):
        frm = ttk.LabelFrame(self, text="新增过滤 Tab", padding=10)
        frm.pack(fill="x", padx=10, pady=(0,10))

        self.var_tab_name   = tk.StringVar()
        self.var_tab_filter = tk.StringVar()
        self.var_tab_len    = tk.IntVar(value=120)

        ttk.Label(frm, text="名称:").grid(row=0, column=0, padx=2, sticky="e")
        ttk.Entry(frm, textvariable=self.var_tab_name, width=15).grid(row=0, column=1, padx=2)

        ttk.Label(frm, text="过滤字符:").grid(row=0, column=2, padx=2, sticky="e")
        ttk.Entry(frm, textvariable=self.var_tab_filter, width=15).grid(row=0, column=3, padx=2)

        ttk.Label(frm, text="后续长度:").grid(row=0, column=4, padx=2, sticky="e")
        ttk.Spinbox(frm, from_=1, to=99999, textvariable=self.var_tab_len, width=8).grid(row=0, column=5, padx=2)

        ttk.Button(frm, text=f"{ICON_PLUS} 添加", command=self.add_filter_tab, bootstyle="primary").grid(row=0, column=6, padx=10)

    # ------------------------------------------------------------------
    # 创建单个 Tab 并返回 frame 对象
    # ------------------------------------------------------------------
    def _add_tab(self, name):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text=name)

        # 按钮栏
        bar = ttk.Frame(tab)
        bar.pack(fill="x", padx=5, pady=2)

        ttk.Button(bar, text=f"{ICON_SAVE} 保存", command=lambda: self.save_tab(tab)).pack(side="left", padx=2)
        ttk.Button(bar, text=f"{ICON_CLEAR} 清空", command=lambda: self.clear_tab(tab)).pack(side="left", padx=2)
        ttk.Button(bar, text=f"{ICON_HIGH} 关键字", command=lambda: self.set_highlight(tab)).pack(side="left", padx=2)
        ttk.Button(bar, text=f"{ICON_CANCEL} 取消高亮", command=lambda: self.clear_highlight(tab)).pack(side="left", padx=2)

        # 文本框
        txt = tk.Text(tab, wrap="none", state="disabled")
        vbar = ttk.Scrollbar(tab, orient="vertical", command=txt.yview)
        hbar = ttk.Scrollbar(tab, orient="horizontal", command=txt.xview)
        txt.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        txt.pack(side="left", fill="both", expand=1)
        vbar.pack(side="right", fill="y")
        hbar.pack(side="bottom", fill="x")

        # 附加属性
        tab._text = txt
        tab._high = {}          # {"keyword":"color"}
        return tab

    # ------------------------------------------------------------------
    # 串口开关
    # ------------------------------------------------------------------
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
        self.btn_toggle.config(text=f"{ICON_OPEN} 关闭串口", bootstyle="danger")
        self.rx_flag.clear()
        self.serial_thread = threading.Thread(target=self.serial_rx_loop, daemon=True)
        self.serial_thread.start()

    def close_serial(self):
        self.rx_flag.set()
        if self.serial and self.serial.is_open:
            self.serial.close()
        self.btn_toggle.config(text=f"{ICON_OPEN} 打开串口", bootstyle="success")

    # ------------------------------------------------------------------
    # 串口接收线程
    # ------------------------------------------------------------------
    def serial_rx_loop(self):
        while not self.rx_flag.is_set():
            try:
                if not self.serial or not self.serial.is_open:
                    break
                data = self.serial.readline()
                if data:
                    line = data.decode(errors="ignore").rstrip()
                    self.rx_queue.put(line)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 主线程定时刷新
    # ------------------------------------------------------------------
    def poll_queue(self):
        while True:
            try:
                line = self.rx_queue.get_nowait()
            except queue.Empty:
                break
            self.write_line(self.raw_frame, line)
            for tab in self.tabs[1:]:
                self.apply_filter(tab, line)
        self.after(100, self.poll_queue)

    # ------------------------------------------------------------------
    # 过滤并写行
    # ------------------------------------------------------------------
    def apply_filter(self, tab, line):
        filt = tab._filter
        length = tab._length
        idx = line.find(filt)
        if idx != -1:
            out = line[idx:idx+len(filt)+length]
            self.write_line(tab, out)

    # ------------------------------------------------------------------
    # 写一行并高亮
    # ------------------------------------------------------------------
    def write_line(self, tab, line):
        txt = tab._text
        txt.configure(state="normal")
        txt.insert("end", line + "\n")
        self._do_highlight(tab, line, txt.index("end-2c"))
        txt.configure(state="disabled")
        txt.see("end")

    def _do_highlight(self, tab, line, start_index):
        for kw, color in tab._high.items():
            offset = 0
            while True:
                idx = line.upper().find(kw.upper(), offset)
                if idx == -1:
                    break
                s = f"{start_index}+{idx}c"
                e = f"{start_index}+{idx+len(kw)}c"
                tab._text.tag_add(kw, s, e)
                tab._text.tag_configure(kw, background=color)
                offset = idx + len(kw)

    # ------------------------------------------------------------------
    # Tab 操作：保存 / 清空 / 高亮 / 取消高亮
    # ------------------------------------------------------------------
    def save_tab(self, tab):
        txt = tab._text
        log = txt.get("1.0", "end-1c")
        if not log.strip():
            messagebox.showinfo("提示", "日志为空")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".log",
            filetypes=[("Log files", "*.log"), ("All files", "*.*")],
            title="保存日志")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(log)
                messagebox.showinfo("完成", f"已保存至\n{os.path.basename(path)}")
            except Exception as e:
                messagebox.showerror("失败", str(e))

    def clear_tab(self, tab):
        tab._text.configure(state="normal")
        tab._text.delete("1.0", "end")
        tab._text.configure(state="disabled")

    def set_highlight(self, tab):
        kw = simpledialog.askstring("高亮关键字", "关键字（多个用英文逗号分隔）:")
        if not kw:
            return
        color = colorchooser.askcolor(title="选择颜色")[1]
        if not color:
            return
        for k in kw.split(","):
            k = k.strip()
            if k:
                tab._high[k] = color
        # 重新高亮已有文本
        self.rehighlight_tab(tab)

    def clear_highlight(self, tab):
        tab._high.clear()
        for tag in tab._text.tag_names():
            if tag != "sel":
                tab._text.tag_delete(tag)

    def rehighlight_tab(self, tab):
        txt = tab._text
        for tag in txt.tag_names():
            if tag != "sel":
                txt.tag_delete(tag)
        lines = txt.get("1.0", "end-1c").splitlines()
        for idx, line in enumerate(lines, 1):
            start_idx = f"{idx}.0"
            self._do_highlight(tab, line, start_idx)

    # ------------------------------------------------------------------
    # 全局关键字管理
    # ------------------------------------------------------------------
    def global_highlight(self):
        win = tb.Toplevel(self)
        win.title("全局关键字")
        win.geometry("400x350")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="输入关键字（用英文逗号分隔）").pack(pady=5)
        text = tk.Text(win, height=6, wrap="word")
        text.pack(fill="x", padx=10)

        color = tk.StringVar(value="#FFFF00")
        ttk.Button(win, text="选择颜色", command=lambda: color.set(colorchooser.askcolor()[1] or color.get())).pack(pady=5)

        def apply_all():
            kw = text.get("1.0", "end").strip()
            if not kw:
                return
            for tab in self.tabs:
                for k in kw.split(","):
                    k = k.strip()
                    if k:
                        tab._high[k] = color.get()
                self.rehighlight_tab(tab)
            win.destroy()

        def clear_all():
            for tab in self.tabs:
                self.clear_highlight(tab)
            win.destroy()

        ttk.Button(win, text="应用全部", command=apply_all, bootstyle="success-outline").pack(pady=5)
        ttk.Button(win, text="全部清除", command=clear_all, bootstyle="warning-outline").pack(pady=5)
        ttk.Button(win, text="取消", command=win.destroy, bootstyle="secondary-outline").pack(pady=5)

    # ------------------------------------------------------------------
    # 新增过滤 Tab
    # ------------------------------------------------------------------
    def add_filter_tab(self):
        name = self.var_tab_name.get().strip()
        filt = self.var_tab_filter.get().strip()
        length = self.var_tab_len.get()
        if not name or not filt:
            messagebox.showwarning("提示", "名称和过滤字符不能为空")
            return
        if any(t._name == name for t in self.tabs):
            messagebox.showwarning("提示", "Tab 名称已存在")
            return
        tab = self._add_tab(name)
        tab._filter = filt
        tab._length = length
        tab._name = name
        self.tabs.append(tab)

        self.var_tab_name.set("")
        self.var_tab_filter.set("")
        self.var_tab_len.set(120)

    # ------------------------------------------------------------------
    # 快捷键
    # ------------------------------------------------------------------
    def _bind_shortcuts(self):
        self.bind("<Control-o>", lambda e: self.toggle_serial())
        self.bind("<Control-q>", lambda e: self.destroy())

    # ------------------------------------------------------------------
    # 退出
    # ------------------------------------------------------------------
    def destroy(self):
        self.close_serial()
        super().destroy()

# =================================================================================
if __name__ == "__main__":
    SerialViewer().mainloop()