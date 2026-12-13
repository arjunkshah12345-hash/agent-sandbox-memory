import os, subprocess as sp
def run(c):
    try: return sp.run(c, shell=True, capture_output=True, text=True, timeout=60).stdout.strip()[:1500]
    except Exception as e: return str(e)
print("KVM:", os.path.exists("/dev/kvm"), run("ls -la /dev/kvm 2>&1"))
print("VIRT FLAGS:", run("grep -oE 'vmx|svm' /proc/cpuinfo | sort | uniq -c"))
print("CPU:", run("nproc; grep -m1 'model name' /proc/cpuinfo"))
print("MEM:", run("free -g | head -2"))
print("DISK:", run("df -h / /kaggle/working 2>&1"))
print("KERNEL:", run("uname -a"))
print("WHOAMI:", run("id; cat /proc/self/status | grep -i cap"))
print("UFFD:", run("cat /proc/sys/vm/unprivileged_userfaultfd 2>&1; ls /dev/userfaultfd 2>&1"))
print("STRACE:", run("which strace || (apt-get install -y strace >/dev/null 2>&1 && which strace)"))
print("STRACE TEST:", run("strace -f -e trace=openat -o /tmp/st.txt ls / >/dev/null 2>&1; wc -l /tmp/st.txt"))
print("DOCKER/PODMAN:", run("which docker podman qemu-system-x86_64 2>&1"))
print("NET:", run("curl -sI https://github.com | head -1"))
