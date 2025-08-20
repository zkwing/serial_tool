#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
串口多 Tab 日志查看器
author: your_name
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import serial
import serial.tools.list_ports
import queue
import time
import re

class SerialViewer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("串口日志查看器")
        self.geometry("900x600")
        self.resizable(True, True)

        # ----------- 串口配置 -----------
        self.serial = None
        self.serial_thread = None
        self.rx_flag = threading.Event()   # 用于安全退出线程

        # ----------- GUI 变量 -----------
        self.var_port = tk.StringVar()
        self.var_baud = tk.StringVar(value="115200")
        self.var_bytesize = tk.StringVar(value="8")
        self.var_parity = tk.StringVar(value="N")
        self.var_stopbits = tk.StringVar(value="1")

        # 日志 Tab 管理
        self.tab_ctrl = ttk.Notebook(self)
        self.tab_ctrl.pack(fill="both", expand=1, padx=5, pady=5)

        # “全局原始日志”Tab（固定）
        self.raw_tab = ttk.Frame(self.tab_ctrl)
        self.tab_ctrl.add(self.raw_tab, text="Raw")
        self.raw_text = self._build_text_widget(self.raw_tab)

        # 动态 Tab 列表 [{"name": "xxx", "filter": "abc", "len": 50, "frame": ..., "text": ...}]
        self.filter_tabs = []

        self.build_config_frame()
        self.build_new_tab_frame()

        # 串口接收队列
        self.rx_queue = queue.Queue()
        self.after(100, self.poll_queue)

    # ===================================================================================
    # 构建配置区
    def build_config_frame(self):
        frm = ttk.LabelFrame(self, text="串口配置", padding=4)
        frm.pack(fill="x", padx=5, pady=2)

        ttk.Label(frm, text="端口:").grid(row=0, column=0, sticky="e")
        cb_ports = ttk.Combobox(frm, textvariable=self.var_port, width=12, state="readonly")
        cb_ports["values"] = [p.device for p in serial.tools.list_ports.comports()]
        cb_ports.grid(row=0, column=1)

        ttk.Label(frm, text="波特率:").grid(row=0, column=2, sticky="e")
        ttk.Combobox(frm, textvariable=self.var_baud,
                     values=["9600", "19200", "38400", "57600", "115200", "230400"],
                     width=8).grid(row=0, column=3)

        ttk.Label(frm, text="数据位:").grid(row=0, column=4, sticky="e")
        ttk.Combobox(frm, textvariable=self.var_bytesize,
                     values=["5", "6", "7", "8"], width=4).grid(row=0, column=5)

        ttk.Label(frm, text="校验:").grid(row=0, column=6, sticky="e")
        ttk.Combobox(frm, textvariable=self.var_parity,
                     values=["N", "E", "O", "M", "S"], width=4).grid(row=0, column=7)

        ttk.Label(frm, text="停止位:").grid(row=0, column=8, sticky="e")
        ttk.Combobox(frm, textvariable=self.var_stopbits,
                     values=["1", "1.5", "2"], width=4).grid(row=0, column=9)

        self.btn_toggle = ttk.Button(frm, text="打开串口", command=self.toggle_serial)
        self.btn_toggle.grid(row=0, column=10, padx=10)

    # ===================================================================================
    # 构建新建过滤 Tab 区
    def build_new_tab_frame(self):
        frm = ttk.LabelFrame(self, text="新增过滤 Tab", padding=4)
        frm.pack(fill="x", padx=5, pady=2)

        ttk.Label(frm, text="Tab 名称:").grid(row=0, column=0)
        self.var_newtab_name = tk.StringVar()
        ttk.Entry(frm, textvariable=self.var_newtab_name, width=12).grid(row=0, column=1)

        ttk.Label(frm, text="过滤字符:").grid(row=0, column=2)
        self.var_newtab_filter = tk.StringVar()
        ttk.Entry(frm, textvariable=self.var_newtab_filter, width=12).grid(row=0, column=3)

        ttk.Label(frm, text="后续长度:").grid(row=0, column=4)
        self.var_newtab_len = tk.IntVar(value=100)
        ttk.Spinbox(frm, from_=1, to=10000, textvariable=self.var_newtab_len, width=6).grid(row=0, column=5)

        ttk.Button(frm, text="添加", command=self.add_filter_tab).grid(row=0, column=6, padx=5)

    # ===================================================================================
    # 串口开关
    def toggle_serial(self):
        if self.serial and self.serial.is_open:
            self.close_serial()
        else:
            self.open_serial()

    def open_serial(self):
        try:
            self.serial = serial.Serial(
                port=self.var_port.get(),
                baudrate=int(self.var_baud.get()),
                bytesize=int(self.var_bytesize.get()),
                parity=self.var_parity.get(),
                stopbits=float(self.var_stopbits.get()),
                timeout=0.1,
                write_timeout=0.1
            )
        except Exception as e:
            messagebox.showerror("串口错误", str(e))
            return

        self.btn_toggle.config(text="关闭串口")
        self.rx_flag.clear()
        self.serial_thread = threading.Thread(target=self.serial_rx_loop, daemon=True)
        self.serial_thread.start()

    def close_serial(self):
        self.rx_flag.set()
        if self.serial and self.serial.is_open:
            self.serial.close()
        self.btn_toggle.config(text="打开串口")

    # ===================================================================================
    # 串口接收线程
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

    # ===================================================================================
    # 主线程定时从队列取数据
    def poll_queue(self):
        while True:
            try:
                line = self.rx_queue.get_nowait()
            except queue.Empty:
                break
            # 1. 写 Raw
            self.write_text(self.raw_text, line)
            # 2. 写各过滤 Tab
            for tab in self.filter_tabs:
                self.apply_filter(tab, line)
        self.after(100, self.poll_queue)

    # ===================================================================================
    # 过滤逻辑
    def apply_filter(self, tab_cfg, line):
        filter_str = tab_cfg["filter"]
        length = tab_cfg["len"]
        idx = line.find(filter_str)
        if idx != -1:
            start = idx
            end = idx + len(filter_str) + length
            out = line[start:end]
            self.write_text(tab_cfg["text"], out)

    # ===================================================================================
    # 新建过滤 Tab
    def add_filter_tab(self):
        name = self.var_newtab_name.get().strip()
        filter_txt = self.var_newtab_filter.get()
        length = self.var_newtab_len.get()
        if not name or not filter_txt:
            messagebox.showwarning("提示", "Tab 名称与过滤字符不能为空")
            return
        # 重复检查
        if any(t["name"] == name for t in self.filter_tabs):
            messagebox.showwarning("提示", "Tab 名称已存在")
            return
        frame = ttk.Frame(self.tab_ctrl)
        text = self._build_text_widget(frame)
        self.tab_ctrl.add(frame, text=name)
        self.filter_tabs.append({
            "name": name,
            "filter": filter_txt,
            "len": length,
            "frame": frame,
            "text": text
        })
        # 清空输入
        self.var_newtab_name.set("")
        self.var_newtab_filter.set("")
        self.var_newtab_len.set(100)

    # ===================================================================================
    # 工具：创建带滚动条的只读 Text
    def _build_text_widget(self, parent):
        frm = ttk.Frame(parent)
        frm.pack(fill="both", expand=1)
        txt = tk.Text(frm, wrap="none", state="disabled")
        vbar = ttk.Scrollbar(frm, orient="vertical", command=txt.yview)
        hbar = ttk.Scrollbar(frm, orient="horizontal", command=txt.xview)
        txt.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        txt.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        frm.rowconfigure(0, weight=1)
        frm.columnconfigure(0, weight=1)
        return txt

    # ===================================================================================
    # 工具：线程安全写入 Text
    def write_text(self, text_widget, line):
        def _append():
            text_widget.configure(state="normal")
            text_widget.insert("end", line + "\n")
            text_widget.configure(state="disabled")
            text_widget.see("end")
        self.after(0, _append)

    # ===================================================================================
    # 退出时关闭串口
    def destroy(self):
        self.close_serial()
        super().destroy()


# =======================================================================================
if __name__ == "__main__":
    app = SerialViewer()
    app.mainloop()