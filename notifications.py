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
