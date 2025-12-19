import tkinter as tk
from tkinter import ttk, messagebox
import serial
import serial.tools.list_ports
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib.animation as animation
from datetime import datetime
from collections import deque
import csv
import os
import threading
import time
import matplotlib.pyplot as plt


plt.rcParams['font.family'] = 'AppleGothic'


DEFAULT_BAUD_RATE = 115200
SAVE_INTERVAL = 10  # 저장 간격 (초)
MAX_POINTS = 100  # 그래프에 표시할 최대 데이터 포인트 수
DATA_FOLDER = 'heart_rate_data'  # 데이터 저장 폴더


class HeartRateApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("심박수 모니터")
        self.root.geometry("800x600")
        self.root.resizable(True, True)

        # 데이터 폴더 생성
        if not os.path.exists(DATA_FOLDER):
            os.makedirs(DATA_FOLDER)

        # 변수 초기화
        self.serial_port = None
        self.running = False
        self.heart_rates = deque(maxlen=MAX_POINTS)
        self.timestamps = deque(maxlen=MAX_POINTS)
        self.current_hr = 0
        self.last_save_time = 0
        self.current_filename = None
        self.ani = None

        self.monitor_mode = False
        self.last_data_time = 0
        self.monitor_thread = None

        self.show_main_menu()

    def clear_window(self):
        for widget in self.root.winfo_children():
            widget.destroy()

    def show_main_menu(self):
        self.clear_window()
        self.stop_measurement()

        main_frame = ttk.Frame(self.root, padding=40)
        main_frame.pack(expand=True, fill='both')

        title_label = ttk.Label(
            main_frame,
            text="심박수 모니터",
            font=('Arial', 24, 'bold')
        )
        title_label.pack(pady=30)

        style = ttk.Style()
        style.configure('Big.TButton', font=('Arial', 14), padding=20)

        measure_btn = ttk.Button(
            main_frame,
            text="측정 시작",
            style='Big.TButton',
            command=self.show_measurement_setup,
            width=25
        )
        measure_btn.pack(pady=15)

        history_btn = ttk.Button(
            main_frame,
            text="과거 기록 조회",
            style='Big.TButton',
            command=self.show_history_list,
            width=25
        )
        history_btn.pack(pady=15)

        exit_btn = ttk.Button(
            main_frame,
            text="종료",
            style='Big.TButton',
            command=self.on_closing,
            width=25
        )
        exit_btn.pack(pady=15)

        file_count = len(self.get_saved_files())
        info_label = ttk.Label(
            main_frame,
            text=f"저장된 기록: {file_count}개",
            font=('Arial', 10)
        )
        info_label.pack(pady=20)

    def show_measurement_setup(self):
        self.clear_window()

        setup_frame = ttk.Frame(self.root, padding=30)
        setup_frame.pack(expand=True, fill='both')

        ttk.Label(
            setup_frame,
            text="측정 설정",
            font=('Arial', 18, 'bold')
        ).pack(pady=20)

        port_frame = ttk.Frame(setup_frame)
        port_frame.pack(pady=10, fill='x')

        ttk.Label(port_frame, text="시리얼 포트:", font=('Arial', 12)).pack(side='left', padx=5)

        ports = [port.device for port in serial.tools.list_ports.comports()]
        if not ports:
            ports = ['포트 없음']

        self.port_var = tk.StringVar(value=ports[0] if ports else '')
        port_combo = ttk.Combobox(
            port_frame,
            textvariable=self.port_var,
            values=ports,
            width=20,
            font=('Arial', 11)
        )
        port_combo.pack(side='left', padx=10)

        refresh_btn = ttk.Button(
            port_frame,
            text="새로 고침",
            width=10,
            command=lambda: self.refresh_ports(port_combo)
        )
        refresh_btn.pack(side='left')

        baud_frame = ttk.Frame(setup_frame)
        baud_frame.pack(pady=10, fill='x')

        ttk.Label(baud_frame, text="Baud Rate:", font=('Arial', 12)).pack(side='left', padx=5)

        self.baud_var = tk.StringVar(value=str(DEFAULT_BAUD_RATE))
        baud_combo = ttk.Combobox(
            baud_frame,
            textvariable=self.baud_var,
            values=['9600', '19200', '38400', '57600', '115200'],
            width=20,
            font=('Arial', 11)
        )
        baud_combo.pack(side='left', padx=10)

        btn_frame = ttk.Frame(setup_frame)
        btn_frame.pack(pady=30)

        start_btn = ttk.Button(
            btn_frame,
            text="측정 시작",
            command=self.start_measurement,
            width=15
        )
        start_btn.pack(side='left', padx=10)

        back_btn = ttk.Button(
            btn_frame,
            text="뒤로",
            command=self.show_main_menu,
            width=15
        )
        back_btn.pack(side='left', padx=10)

    def refresh_ports(self, combo):
        ports = [port.device for port in serial.tools.list_ports.comports()]
        if not ports:
            ports = ['포트 없음']
        combo['values'] = ports
        if ports:
            self.port_var.set(ports[0])

    def start_measurement(self):
        port = self.port_var.get()
        if port == '포트 없음' or not port:
            messagebox.showerror("오류", "시리얼 포트를 선택해주세요.")
            return

        try:
            baud = int(self.baud_var.get())
            self.serial_port = serial.Serial(port=port, baudrate=baud, timeout=1)
        except serial.SerialException as e:
            messagebox.showerror("연결 오류", f"포트 연결 실패:\n{e}")
            return

        self.heart_rates.clear()
        self.timestamps.clear()
        self.current_hr = 0
        self.running = True
        self.last_save_time = time.time()
        self.last_data_time = time.time()  # 추가
        self.monitor_mode = False  # 추가: 측정 시작 시 모니터 모드 초기화

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.current_filename = os.path.join(DATA_FOLDER, f'heartrate_{timestamp}.csv')
        self._init_csv()

        self.show_measurement_screen()

        self.reader_thread = threading.Thread(
            target= self.serial_reader,
            daemon=True
        )
        self.reader_thread.start()

    def show_measurement_screen(self):
        self.clear_window()

        info_frame = ttk.Frame(self.root, padding=10)
        info_frame.pack(fill='x')

        self.hr_label = ttk.Label(
            info_frame,
            text="-- BPM",
            font=('Arial', 32, 'bold'),
            foreground='red'
        )
        self.hr_label.pack(side='left', padx=20)

        mode_text = f"포트: {self.port_var.get()}"
        self.status_label = ttk.Label(
            info_frame,
            text=f"측정 중 ({mode_text})",
            font=('Arial', 11),
            foreground='green'
        )
        self.status_label.pack(side='left', padx=20)

        stop_btn = ttk.Button(
            info_frame,
            text="측정 중지",
            command=self.show_main_menu
        )
        stop_btn.pack(side='right', padx=10)

        self.monitor_var = tk.BooleanVar(value=self.monitor_mode)
        self.monitor_btn = ttk.Checkbutton(
            info_frame,
            text="모니터 모드",
            variable=self.monitor_var,
            command=self.toggle_monitor_mode
        )
        self.monitor_btn.pack(side='right', padx=10)

        self.monitor_status_label = ttk.Label(
            info_frame,
            text="",
            font=('Arial', 10),
            foreground='orange'
        )
        self.monitor_status_label.pack(side='right', padx=5)

        graph_frame = ttk.Frame(self.root)
        graph_frame.pack(expand=True, fill='both', padx=10, pady=10)

        self.fig = Figure(figsize=(10, 6), dpi=100)
        self.ax = self.fig.add_subplot(111)

        self.canvas = FigureCanvasTkAgg(self.fig, master=graph_frame)
        self.canvas.get_tk_widget().pack(expand=True, fill='both')

        self.ani = animation.FuncAnimation(
            self.fig,
            self.update_graph,
            interval=200,
            cache_frame_data=False
        )
        self.canvas.draw()

    def update_graph(self, frame):
        self.ax.clear()

        if len(self.heart_rates) > 0:
            hr_data = list(self.heart_rates)
            x_values = range(len(hr_data))
            self.ax.plot(x_values, hr_data, 'r-', linewidth=2)
            self.ax.fill_between(x_values, hr_data, alpha=0.3, color='red')

            self.hr_label.config(text=f"{self.current_hr} BPM")

        self.ax.set_xlabel('샘플')
        self.ax.set_ylabel('심박수 (BPM)')
        self.ax.set_ylim(50, 130)
        self.ax.grid(True, alpha=0.3)

        self.ax.axhline(y=80, color='green', linestyle='--', alpha=0.5)
        self.ax.axhline(y=100, color='green', linestyle='--', alpha=0.5)
        self.ax.set_title('실시간 심박수', fontsize=12)

    def serial_reader(self):
        while self.running:
            try:
                if self.serial_port and self.serial_port.in_waiting > 0:
                    raw_data = self.serial_port.readline().decode('utf-8').strip()
                    hr = self._parse_heart_rate(raw_data)

                    if hr is not None and 30 <= hr <= 220:
                        self._add_data_point(hr)
            except Exception as e:
                print(f"읽기 오류: {e}")
            time.sleep(0.05)

    def _add_data_point(self, hr):
        now = datetime.now()
        self.current_hr = hr
        self.heart_rates.append(hr)
        self.timestamps.append(now)

        self.last_data_time = time.time()

        if time.time() - self.last_save_time >= SAVE_INTERVAL:
            timestamp_str = now.strftime('%Y-%m-%d %H:%M:%S')
            self._save_to_csv(timestamp_str, hr)
            self.last_save_time = time.time()

    def _parse_heart_rate(self, data):
        try:
            return int(data.strip())
        except (ValueError, AttributeError):
            return None

    def _init_csv(self):
        with open(self.current_filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['시각', '심박수(BPM)'])

    def _save_to_csv(self, timestamp, hr):
        with open(self.current_filename, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([timestamp, hr])
        print(f"[저장] {timestamp} - {hr} BPM")

    def stop_measurement(self):
        self.running = False
        self.monitor_mode = False  # 추가
        if self.ani is not None:
            try:
                if self.ani.event_source is not None:
                    self.ani.event_source.stop()
            except Exception:
                pass
            self.ani = None
        if self.serial_port is not None and self.serial_port.is_open:
            self.serial_port.close()
            self.serial_port = None

    def get_saved_files(self):
        if not os.path.exists(DATA_FOLDER):
            return []
        files = [f for f in os.listdir(DATA_FOLDER) if f.endswith('.csv')]
        files.sort(reverse=True)  # 최신순 정렬
        return files

    def show_history_list(self):
        self.clear_window()

        history_frame = ttk.Frame(self.root, padding=20)
        history_frame.pack(expand=True, fill='both')

        ttk.Label(
            history_frame,
            text="과거 기록 조회",
            font=('Arial', 18, 'bold')
        ).pack(pady=10)

        list_frame = ttk.Frame(history_frame)
        list_frame.pack(expand=True, fill='both', pady=10)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side='right', fill='y')

        self.file_listbox = tk.Listbox(
            list_frame,
            font=('Arial', 12),
            height=15,
            yscrollcommand=scrollbar.set
        )
        self.file_listbox.pack(expand=True, fill='both')
        scrollbar.config(command=self.file_listbox.yview)

        files = self.get_saved_files()
        if files:
            for f in files:
                display_name = self._format_filename(f)
                self.file_listbox.insert(tk.END, display_name)
        else:
            self.file_listbox.insert(tk.END, "(저장된 기록이 없습니다)")

        self.file_listbox.bind('<Double-Button-1>', self.on_file_select)

        btn_frame = ttk.Frame(history_frame)
        btn_frame.pack(pady=15)

        view_btn = ttk.Button(
            btn_frame,
            text="그래프 보기",
            command=self.view_selected_file,
            width=15
        )
        view_btn.pack(side='left', padx=10)

        delete_btn = ttk.Button(
            btn_frame,
            text="삭제",
            command=self.delete_selected_file,
            width=15
        )
        delete_btn.pack(side='left', padx=10)

        back_btn = ttk.Button(
            btn_frame,
            text="뒤로",
            command=self.show_main_menu,
            width=15
        )
        back_btn.pack(side='left', padx=10)

        self.file_list = files

    def _format_filename(self, filename):
        try:
            name = filename.replace('heartrate_', '').replace('.csv', '')
            date_part, time_part = name.split('_')
            formatted = f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]} {time_part[:2]}:{time_part[2:4]}:{time_part[4:6]}"
            return formatted
        except:
            return filename

    def on_file_select(self, event):
        self.view_selected_file()

    def view_selected_file(self):
        selection = self.file_listbox.curselection()
        if not selection:
            messagebox.showwarning("알림", "파일을 선택해주세요.")
            return

        if not self.file_list:
            return

        idx = selection[0]
        filename = self.file_list[idx]
        filepath = os.path.join(DATA_FOLDER, filename)

        self.show_history_graph(filepath)

    def delete_selected_file(self):
        selection = self.file_listbox.curselection()
        if not selection:
            messagebox.showwarning("알림", "파일을 선택해주세요.")
            return

        if not self.file_list:
            return

        idx = selection[0]
        filename = self.file_list[idx]

        if messagebox.askyesno("삭제 확인", f"정말 삭제하시겠습니까?\n{self._format_filename(filename)}"):
            filepath = os.path.join(DATA_FOLDER, filename)
            os.remove(filepath)
            self.show_history_list()  # 목록 새로고침

    def show_history_graph(self, filepath):
        self.clear_window()

        timestamps = []
        heart_rates = []

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                reader = csv.reader(f)
                next(reader)  # 헤더 스킵
                for row in reader:
                    if len(row) >= 2:
                        timestamps.append(row[0])
                        heart_rates.append(int(row[1]))
        except Exception as e:
            messagebox.showerror("오류", f"파일 읽기 실패:\n{e}")
            self.show_history_list()
            return

        if not heart_rates:
            messagebox.showinfo("알림", "데이터가 없습니다.")
            self.show_history_list()
            return

        info_frame = ttk.Frame(self.root, padding=10)
        info_frame.pack(fill='x')

        filename = os.path.basename(filepath)
        ttk.Label(
            info_frame,
            text=f"📊 {self._format_filename(filename)}",
            font=('Arial', 14, 'bold')
        ).pack(side='left', padx=10)

        avg_hr = sum(heart_rates) / len(heart_rates)
        min_hr = min(heart_rates)
        max_hr = max(heart_rates)

        stats_text = f"평균: {avg_hr:.1f} BPM | 최소: {min_hr} BPM | 최대: {max_hr} BPM | 기록: {len(heart_rates)}개"
        ttk.Label(
            info_frame,
            text=stats_text,
            font=('Arial', 10)
        ).pack(side='left', padx=20)

        back_btn = ttk.Button(
            info_frame,
            text="뒤로",
            command=self.show_history_list
        )
        back_btn.pack(side='right', padx=10)

        graph_frame = ttk.Frame(self.root)
        graph_frame.pack(expand=True, fill='both', padx=10, pady=10)

        fig = Figure(figsize=(10, 6), dpi=100)
        ax = fig.add_subplot(111)

        x_values = range(len(heart_rates))
        ax.plot(x_values, heart_rates, 'b-', linewidth=2, marker='o', markersize=4)
        ax.fill_between(x_values, heart_rates, alpha=0.3, color='blue')

        ax.set_xlabel('기록 순서')
        ax.set_ylabel('심박수 (BPM)')
        ax.set_ylim(70, 130)
        ax.grid(True, alpha=0.3)

        ax.axhline(y=80, color='green', linestyle='--', alpha=0.5, label='정상 범위')
        ax.axhline(y=100, color='green', linestyle='--', alpha=0.5)

        ax.axhline(y=avg_hr, color='orange', linestyle='-', alpha=0.7, label=f'평균: {avg_hr:.1f}')
        ax.legend()

        ax.set_title('심박수 기록', fontsize=12)

        canvas = FigureCanvasTkAgg(fig, master=graph_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(expand=True, fill='both')

    def toggle_monitor_mode(self):
        self.monitor_mode = self.monitor_var.get()

        if self.monitor_mode:
            self.last_data_time = time.time()  # 타이머 리셋
            self.monitor_status_label.config(text="[모니터 ON]", foreground='orange')

            self.monitor_thread = threading.Thread(
                target=self.monitor_checker,
                daemon=True
            )
            self.monitor_thread.start()
        else:
            self.monitor_status_label.config(text="")

    def monitor_checker(self):
        while self.running and self.monitor_mode:
            alert_needed = False
            alert_reason = ""

            # 조건 1: 심박수 50 이하
            if self.current_hr > 0 and self.current_hr <= 50:
                alert_needed = True
                alert_reason = f"저심박 ({self.current_hr} BPM)"

            # 조건 2: 심박수 130 이상
            elif self.current_hr >= 130:
                alert_needed = True
                alert_reason = f"고심박 ({self.current_hr} BPM)"

            # 조건 3: 5초 이상 응답 없음
            elif self.last_data_time > 0 and (time.time() - self.last_data_time) >= 5:
                alert_needed = True
                alert_reason = "심박수 감지 되지 않음 (5초+)"

            if alert_needed:
                self.send_alert(alert_reason)

            time.sleep(2)  # 2초마다 체크

    def send_alert(self, reason):
        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(b'E')
                print(f"[경고 전송] E - 사유: {reason}")

                self.root.after(0, lambda: self.monitor_status_label.config(
                    text=f"[경고: {reason}]",
                    foreground='red'
                ))
        except Exception as e:
            print(f"경고 전송 실패: {e}")
    def on_closing(self):
        self.stop_measurement()
        self.root.destroy()

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.root.mainloop()


if __name__ == "__main__":
    app = HeartRateApp()
    app.run()