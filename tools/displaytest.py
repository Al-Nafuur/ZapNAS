"""Run on the box: compares how long the front display keeps a text. Turn off the ZapNAS display first."""
import fcntl, os, struct, sys, time
DEV = sys.argv[1] if len(sys.argv) > 1 else "/dev/oled0"
PAUSE = float(sys.argv[2]) if len(sys.argv) > 2 else 4


def dev(mode):
    fd = os.open(DEV, os.O_RDWR)
    if mode:
        try:
            fcntl.ioctl(fd, 0x1015, struct.pack("i", 1))
        except OSError as e:
            print("   switching mode: %s" % e)
    return fd


for label, mode, keep in (("A open", True, True), ("B open", False, True), ("C closed", False, False)):
    print("Test %s: three texts in a row, %d s each" % (label, PAUSE), flush=True)
    fd = dev(mode)
    for n in "123":
        count = os.write(fd, ("%s TEXT %s" % (label[0], n)).ljust(12).encode())
        print("   text %s (%d characters)" % (n, count), flush=True)
        if not keep:
            os.close(fd)
        time.sleep(PAUSE)
        if not keep:
            fd = dev(mode)
    os.close(fd)
