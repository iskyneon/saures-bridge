import subprocess
from pathlib import Path
from email.message import EmailMessage

def notify(lines):
    target=Path("notify.txt")
    if not target.exists():
        return
    address=target.read_text().strip()
    if not address:
        return
    msg=EmailMessage()
    msg["To"]=address
    msg["Subject"]="Saures Bridge · результат отправки"
    msg.set_content("\n".join(lines))
    subprocess.run(["/usr/sbin/sendmail","-i","-t"],input=msg.as_bytes(),timeout=30,check=True)

def configure(address):
    import re
    from bridge import check
    check(not address or re.fullmatch(r"[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+",address),"Проверьте адрес")
    if address:
        check(Path("/usr/sbin/sendmail").exists(),"На сервере нет sendmail")
    Path("notify.txt").write_text(address)
    if address:
        notify(["Проверка уведомлений Saures Bridge"])
