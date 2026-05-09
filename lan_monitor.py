#!/usr/bin/env python3
"""
=========================================================
          LAN & WAN Diagnostic Monitor
=========================================================

What is this?
-------------
This is a standalone diagnostic tool designed to help you instantly 
identify network issues. It runs a series of tests to figure out if a 
network slowdown is happening inside your house (LAN) or outside 
your house (WAN/Internet).

What does it do?
----------------
Phase 1: LAN Diagnostics
  - Pings the Asus Gateway (Router) to check local Wi-Fi stability.
  - Pings the Synology NAS to check internal routing.
  - Runs a high-speed `iperf3` bandwidth test against the NAS.

Phase 2: WAN Diagnostics (Internet)
  - Pings Chunghwa Telecom (CHT) DNS to test local ISP routing.
  - Pings Google DNS for redundancy.
  - Runs a full Speedtest.net bandwidth test to check local Taiwan speeds.
    -> Concurrently measures Loaded Latency (Ping under load) to detect 
       and warn about Bufferbloat!
  - Runs a pure HTTP download test to California (US West Coast) to 
    check international connection quality (bypasses speedtest limits).

Prerequisites
-------------
NONE! Just run this script. 
If your Windows machine is missing `iperf3` or `speedtest-cli`, this 
script is smart enough to transparently download and configure them in 
a hidden folder automatically.

Usage
-----
Open a terminal / command prompt and run:
    python lan_monitor.py
=========================================================
"""
import os
import sys
import platform
import subprocess
import urllib.request
import zipfile
import shutil
import re
import threading
from datetime import datetime

# Configuration
GATEWAY_IP = "192.168.0.1"
NAS_IP = "192.168.0.111"
IPERF_PORT = "5201"
PING_COUNT = 4

# WAN Configuration
CHT_DNS = "168.95.1.1"
GOOGLE_DNS = "8.8.8.8"

# Download URLs
WIN_IPERF_URL = "https://iperf.fr/download/windows/iperf-3.1.3-win64.zip"
SPEEDTEST_CLI_URL = "https://raw.githubusercontent.com/sivel/speedtest-cli/master/speedtest.py"

class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'

def print_heading(title, step=None):
    print(f"\n{Colors.CYAN}========================================{Colors.ENDC}")
    if step:
        print(f"{Colors.BOLD}{Colors.CYAN} {step} {title}{Colors.ENDC}")
    else:
        print(f"{Colors.CYAN} {title}{Colors.ENDC}")
    print(f"{Colors.CYAN}========================================{Colors.ENDC}")

def ping_host(host, display_name):
    print(f"{Colors.WARNING}Testing connectivity to {display_name} ({host})...{Colors.ENDC}")
    
    current_os = platform.system().lower()
    
    if current_os == "windows":
        ping_cmd = ["ping", "-n", str(PING_COUNT), host]
    else:
        ping_cmd = ["ping", "-c", str(PING_COUNT), host]

    try:
        process = subprocess.Popen(ping_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stdout, _ = process.communicate()
        
        if process.returncode == 0:
            print(f"  Status:      {Colors.GREEN}ONLINE{Colors.ENDC}")
            
            # Parse output for latency
            if current_os == "windows":
                match = re.search(r"Average = (\d+)ms", stdout, re.IGNORECASE)
                if match:
                    avg_latency = int(match.group(1))
                    print(f"  Latency:     Avg: {avg_latency}ms")
                    if avg_latency > 100:
                        print(f"  {Colors.FAIL}[!] Warning: High latency detected.{Colors.ENDC}")
                else:
                    print("  Latency:     Unknown (could not parse output)")
            else:
                match = re.search(r"min/avg/max/.*? = [\d\.]+/(.*?)/", stdout)
                if match:
                    avg_latency = float(match.group(1))
                    print(f"  Latency:     Avg: {avg_latency}ms")
                    if avg_latency > 100:
                        print(f"  {Colors.FAIL}[!] Warning: High latency detected.{Colors.ENDC}")
                else:
                    print("  Latency:     Unknown (could not parse output)")
            return True
        else:
            print(f"  Status:      {Colors.FAIL}OFFLINE (Host Unreachable or Request Timed Out){Colors.ENDC}")
            return False
            
    except Exception as e:
        print(f"  {Colors.FAIL}Error executing ping: {e}{Colors.ENDC}")
        return False

def ensure_iperf3():
    current_os = platform.system().lower()
    bin_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bin")
    
    if current_os == "windows":
        iperf_exe = os.path.join(bin_dir, "iperf3.exe")
        
        if os.path.exists(iperf_exe):
            return iperf_exe
            
        system_iperf = shutil.which("iperf3")
        if system_iperf:
            return system_iperf
            
        print(f"  {Colors.BLUE}[*] iperf3 not found. Downloading for Windows...{Colors.ENDC}")
        os.makedirs(bin_dir, exist_ok=True)
        zip_path = os.path.join(bin_dir, "iperf3.zip")
        
        try:
            urllib.request.urlretrieve(WIN_IPERF_URL, zip_path)
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(bin_dir)
            for root, dirs, files in os.walk(bin_dir):
                if "iperf3.exe" in files:
                    extracted_exe = os.path.join(root, "iperf3.exe")
                    if extracted_exe != iperf_exe:
                        shutil.copy(extracted_exe, iperf_exe)
                    
                    if "cygwin1.dll" in files:
                        shutil.copy(os.path.join(root, "cygwin1.dll"), os.path.join(bin_dir, "cygwin1.dll"))
                    break
            if os.path.exists(zip_path):
                os.remove(zip_path)
            return iperf_exe
        except Exception as e:
            print(f"  {Colors.FAIL}[!] Failed to auto-download iperf3: {e}{Colors.ENDC}")
            return None
    else:
        iperf_bin = shutil.which("iperf3")
        if not iperf_bin:
            print(f"  {Colors.FAIL}[!] iperf3 not found. Please install via your package manager.{Colors.ENDC}")
            return None
        return iperf_bin

def run_iperf_test(host, port):
    print(f"{Colors.WARNING}Running LAN Throughput Test to NAS ({host}:{port})...{Colors.ENDC}")
    
    iperf_path = ensure_iperf3()
    if not iperf_path:
        return
        
    print("  Starting 10-second LAN bandwidth test...")
    try:
        cmd = [iperf_path, "-c", host, "-p", str(port), "-f", "m"]
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        
        output_lines = []
        for line in process.stdout:
            output_lines.append(line.strip())
            if "error" in line.lower():
                print(f"  {Colors.FAIL}[!] iperf3 Error: {line.strip()}{Colors.ENDC}")
            elif "sender" in line or "receiver" in line:
                print(f"  > {line.strip()}")
                
        process.wait()
        if process.returncode == 0:
            print(f"  {Colors.GREEN}LAN Throughput test completed successfully.{Colors.ENDC}")
        else:
            print(f"  {Colors.FAIL}Test failed or was interrupted.{Colors.ENDC}")
            for line in output_lines:
                if "sender" not in line and "receiver" not in line and line:
                    print(f"  {Colors.FAIL}{line}{Colors.ENDC}")
    except Exception as e:
        print(f"  {Colors.FAIL}Failed to execute iperf3: {e}{Colors.ENDC}")

def ensure_speedtest_cli():
    bin_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bin")
    speedtest_script = os.path.join(bin_dir, "speedtest.py")
    
    if os.path.exists(speedtest_script):
        return speedtest_script
        
    print(f"  {Colors.BLUE}[*] speedtest-cli not found. Downloading transparently...{Colors.ENDC}")
    os.makedirs(bin_dir, exist_ok=True)
    
    try:
        urllib.request.urlretrieve(SPEEDTEST_CLI_URL, speedtest_script)
        return speedtest_script
    except Exception as e:
        print(f"  {Colors.FAIL}[!] Failed to download speedtest-cli: {e}{Colors.ENDC}")
        return None

def monitor_loaded_latency(stop_event, results):
    """Runs a continuous ping in the background to measure loaded latency."""
    current_os = platform.system().lower()
    host = GOOGLE_DNS
    if current_os == "windows":
        ping_cmd = ["ping", "-t", host]
    else:
        ping_cmd = ["ping", host]
        
    try:
        process = subprocess.Popen(ping_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        max_latency = 0
        
        while not stop_event.is_set():
            line = process.stdout.readline()
            if not line:
                break
            
            if current_os == "windows":
                match = re.search(r"time[=<](\d+)ms", line, re.IGNORECASE)
                if match:
                    max_latency = max(max_latency, int(match.group(1)))
            else:
                match = re.search(r"time=([\d\.]+)\s*ms", line)
                if match:
                    max_latency = max(max_latency, float(match.group(1)))
                    
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
        results['max_latency'] = max_latency
    except Exception:
        results['max_latency'] = 0

def run_wan_speedtest():
    speedtest_path = ensure_speedtest_cli()
    if not speedtest_path:
        return

    # Test 1: Nearest Server (Auto-select) with Bufferbloat Monitoring
    print(f"{Colors.WARNING}Running WAN Internet Speed Test (Nearest Server)...{Colors.ENDC}")
    print(f"  {Colors.BLUE}This may take 30-60 seconds. Measuring Bufferbloat concurrently...{Colors.ENDC}")
    
    stop_event = threading.Event()
    latency_results = {'max_latency': 0}
    ping_thread = threading.Thread(target=monitor_loaded_latency, args=(stop_event, latency_results))
    ping_thread.daemon = True
    ping_thread.start()
    
    try:
        cmd_local = [sys.executable, speedtest_path, "--simple"]
        process_local = subprocess.Popen(cmd_local, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            stdout_local, stderr_local = process_local.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            process_local.kill()
            stdout_local, stderr_local = process_local.communicate()
            stderr_local += "\nTimeoutExpired: Speedtest stalled for 120s."
        
        # Stop background ping
        stop_event.set()
        ping_thread.join(timeout=2)
        
        if process_local.returncode == 0:
            idle_ping = 0
            for line in stdout_local.strip().split('\n'):
                print(f"  {Colors.GREEN}> {line}{Colors.ENDC}")
                if "Ping:" in line:
                    match = re.search(r"([\d\.]+)\s*ms", line)
                    if match:
                        idle_ping = float(match.group(1))
                        
            print(f"  {Colors.GREEN}Local WAN Speedtest completed successfully.{Colors.ENDC}")
            
            # Report Bufferbloat
            max_loaded = latency_results.get('max_latency', 0)
            print(f"  > Max Loaded Latency: {max_loaded} ms")
            if max_loaded > (idle_ping + 30):
                print(f"  {Colors.FAIL}  [!] BUFFERBLOAT DETECTED: Latency spiked heavily under load!{Colors.ENDC}")
            else:
                print(f"  {Colors.GREEN}  [OK] Network responsiveness is excellent (No significant bufferbloat).{Colors.ENDC}")
        else:
            print(f"  {Colors.FAIL}Local WAN Speedtest failed.{Colors.ENDC}")
            if "403" in stderr_local:
                print(f"  {Colors.FAIL}  -> Ookla rejected the connection (HTTP 403 Forbidden). Try again later.{Colors.ENDC}")
            else:
                print(f"  {Colors.FAIL}{stderr_local.strip()}{Colors.ENDC}")
    except Exception as e:
        stop_event.set()
        print(f"  {Colors.FAIL}Failed to execute speedtest: {e}{Colors.ENDC}")

    # Test 2: Distant Server (US West Coast - Linode Fremont, CA)
    print(f"\n{Colors.WARNING}Running WAN Download Speed Test (US West Coast - Fremont, CA)...{Colors.ENDC}")
    print(f"  {Colors.BLUE}Testing connection quality to outside of Taiwan (Pure HTTP)...{Colors.ENDC}")
    try:
        import time
        start_time = time.time()
        # Download up to 30MB of a 100MB file to calculate speed quickly
        req = urllib.request.urlopen("http://speedtest.fremont.linode.com/100MB-fremont.bin", timeout=15)
        chunk_size = 1024 * 1024  # 1MB chunks
        bytes_downloaded = 0
        target_bytes = 30 * 1024 * 1024 # 30MB limit
        
        while bytes_downloaded < target_bytes:
            data = req.read(chunk_size)
            if not data:
                break
            bytes_downloaded += len(data)
            
        elapsed = time.time() - start_time
        mbps = (bytes_downloaded * 8) / (1024 * 1024 * elapsed)
        
        print(f"  {Colors.GREEN}> Downloaded: {bytes_downloaded / (1024*1024):.1f} MB in {elapsed:.2f}s{Colors.ENDC}")
        print(f"  {Colors.GREEN}> Download Speed: {mbps:.2f} Mbit/s{Colors.ENDC}")
        print(f"  {Colors.GREEN}US West Coast Download Test completed successfully.{Colors.ENDC}")
        
    except Exception as e:
        print(f"  {Colors.FAIL}US West Coast Speedtest failed.{Colors.ENDC}")
        print(f"  {Colors.FAIL}  -> {e}{Colors.ENDC}")

class Logger(object):
    def __init__(self, filename):
        self.terminal = sys.stdout
        self.log = open(filename, "w", encoding="utf-8")
        self.ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')

    def write(self, message):
        self.terminal.write(message)
        clean_msg = self.ansi_escape.sub('', message)
        self.log.write(clean_msg)
        self.log.flush()

    def flush(self):
        self.terminal.flush()
        self.log.flush()

def main():
    if platform.system().lower() == "windows":
        os.system("")
        
    # Setup dual-logging to file (stripping colors for the file)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_filename = f"lan_monitor_{timestamp}.log"
    sys.stdout = Logger(log_filename)
        
    print_heading("LAN & WAN Diagnostic Tool (Python)")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Host: {platform.node()}")
    print(f"Logging to: {log_filename}")

    # ==========================
    # PHASE 1: LAN DIAGNOSTICS
    # ==========================
    print_heading("PHASE 1: LOCAL AREA NETWORK (LAN)", ">>")
    
    print_heading("1. Gateway Check (Asus Router)")
    gateway_online = ping_host(GATEWAY_IP, "Asus XT12 Gateway")

    print_heading("2. NAS Connectivity Check")
    nas_online = ping_host(NAS_IP, "Synology NAS")

    print_heading("3. LAN Bandwidth Check")
    if nas_online:
        run_iperf_test(NAS_IP, IPERF_PORT)
    else:
        print(f"  {Colors.FAIL}[!] Skipping iperf3 test because NAS is unreachable.{Colors.ENDC}")

    # ==========================
    # PHASE 2: WAN DIAGNOSTICS
    # ==========================
    print_heading("PHASE 2: WIDE AREA NETWORK (WAN / INTERNET)", ">>")
    
    if not gateway_online:
        print(f"  {Colors.FAIL}[!] Gateway is offline. Skipping WAN tests as internet is unreachable.{Colors.ENDC}")
    else:
        print_heading("1. ISP Latency Check (Chunghwa Telecom DNS)")
        wan_online_cht = ping_host(CHT_DNS, "CHT DNS (168.95.1.1)")
        
        print_heading("2. Internet Latency Check (Google DNS)")
        wan_online_google = ping_host(GOOGLE_DNS, "Google DNS (8.8.8.8)")
        
        print_heading("3. WAN Bandwidth Check (Speedtest)")
        if wan_online_cht or wan_online_google:
            run_wan_speedtest()
        else:
            print(f"  {Colors.FAIL}[!] Internet appears to be completely down. Skipping Speedtest.{Colors.ENDC}")

    print_heading("Diagnostics Complete")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Colors.FAIL}Test aborted by user.{Colors.ENDC}")
