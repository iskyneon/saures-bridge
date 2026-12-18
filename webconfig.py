"""Interactive provisioning, invoked as the unprivileged bridge user."""
import getpass, hashlib, ipaddress, json, os, secrets, socket, subprocess, sys
from pathlib import Path
from bridge import save

def digest(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=32768,r=8,p=2,maxmem=67108864).hex()

def settings():
    return json.loads(Path("web.json").read_text()) if Path("web.json").exists() else {}

def addresses():
    result=["127.0.0.1"]
    try:
        for i in json.loads(subprocess.check_output(["ip","-j","-4","addr","show","up"],stderr=subprocess.DEVNULL)):
            for a in i.get("addr_info",[]):
                if a["local"] not in result:
                    result.append(a["local"])
    except (OSError,ValueError,subprocess.CalledProcessError):
        pass
    return result

def info(c):
    if not c:
        print("Сначала выполните sauresctl web-setup")
        return
    for ip in (addresses() if c["ip"]=="0.0.0.0" else [c["ip"]]):
        print(f"https://{ip}:{c['port']}/")
    print("Логин: admin")
    subprocess.run(["openssl","x509","-in","web.crt","-noout","-fingerprint","-sha256"],check=True)

def configure():
    old=settings()
    ips=addresses()
    print("Доступные IPv4:",", ".join(ips))
    print("127.0.0.1 — только сервер. Для локальной сети укажите IP сервера в LAN.")
    while True:
        host=old.get("ip","127.0.0.1")
        port=old.get("port",8787)
        try:
            host=str(ipaddress.IPv4Address(input(f"IP кабинета [{host}]: ").strip() or host))
            port=int(input(f"Порт [{port}]: ").strip() or port)
            if not 1024<=port<=65535 or ipaddress.ip_address(host).is_multicast:
                raise ValueError()
            if host=="0.0.0.0" and input("Слушать ВСЕ интерфейсы? [y/N] ").strip().lower()!="y":
                continue
            with socket.socket() as s:
                s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                s.bind((host,port))
            break
        except (ValueError,OSError):
            print("Нужны локальный IPv4 и свободный порт от 1024 до 65535.")
    c=dict(old,ip=host,port=port)
    while True:
        pwd=getpass.getpass("Пароль admin"+(" [Enter — сохранить]" if old else "")+": ")
        if old and not pwd:
            break
        if not pwd.strip():
            print("Введите непустой пароль.")
            continue
        if pwd!=getpass.getpass("Повторите пароль: "):
            print("Пароли не совпадают. Попробуйте ещё раз.")
            continue
        c["salt"]=secrets.token_hex(16)
        c["hash"]=digest(pwd,c["salt"])
        break
    names=sorted(ips if host=="0.0.0.0" else [host])
    if names!=old.get("names") or not all(Path(p).exists() for p in ("web.key","web.crt")) or subprocess.call(
            ["openssl","x509","-in","web.crt","-noout","-checkend","2592000"],stdout=subprocess.DEVNULL):
        subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
            "-days","365","-nodes","-subj","/CN=Saures Bridge","-addext","subjectAltName="+",".join("IP:"+ip for ip in names),
            "-keyout","web.key.tmp","-out","web.crt.tmp"],check=True,stderr=subprocess.PIPE)
        for f in ("web.key","web.crt"):
            os.replace(f+".tmp",f)
    c["names"]=names
    save("web.json",c)
    info(c)

if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="setup":
        configure()
    else:
        info(settings())
