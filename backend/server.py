"""XELLA Stars API. Run behind HTTPS; keep secrets in environment."""
import os, json, time, hmac, hashlib, sqlite3, secrets, urllib.request, threading
from urllib.parse import parse_qsl
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
TOKEN=os.environ.get("BOT_TOKEN","")
HOOK=os.environ.get("WEBHOOK_SECRET","")
ORIGIN="https://xellanoname.github.io"
DB=os.environ.get("DATABASE_PATH","xella.sqlite")
CAT=json.loads(os.environ.get("CATALOG_JSON","{\"101\":{\"stars\":300},\"102\":{\"stars\":1000},\"103\":{\"stars\":1000},\"104\":{\"stars\":2000},\"105\":{\"stars\":200},\"106\":{\"stars\":2200},\"107\":{\"stars\":600},\"108\":{\"stars\":1100}}"))
DATABASE_URL=os.environ.get("DATABASE_URL","")
LIVE=os.environ.get("PAYMENTS_ENABLED")=="1" and bool(DATABASE_URL)
ADMINS=set(os.environ.get("ADMIN_IDS","").split(","))
class PgConnection:
    def __enter__(self):
        import psycopg
        from psycopg.rows import dict_row
        self.conn=psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=8, sslmode="require", prepare_threshold=None)
        self.conn.execute("CREATE SCHEMA IF NOT EXISTS xella_private")
        self.conn.execute("SET search_path TO xella_private")
        return self
    def execute(self,sql,params=()):
        return self.conn.execute(sql.replace("?", "%s"),params)
    def __exit__(self,typ,val,tb):
        try:
            if typ: self.conn.rollback()
            else: self.conn.commit()
        finally: self.conn.close()
class LocalConnection:
    def __enter__(self):
        self.conn=sqlite3.connect(DB,timeout=10)
        self.conn.row_factory=sqlite3.Row
        return self.conn
    def __exit__(self,typ,val,tb):
        try:
            if typ: self.conn.rollback()
            else: self.conn.commit()
        finally: self.conn.close()
def db():
    return PgConnection() if DATABASE_URL else LocalConnection()
def init_db():
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT, username TEXT, joined BIGINT)")
        c.execute("CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, uid TEXT, items TEXT, amount INTEGER, status TEXT, charge TEXT UNIQUE, created BIGINT)")
        c.execute("CREATE INDEX IF NOT EXISTS orders_uid_created ON orders(uid,created)")
DATABASE_READY=False
def auth(raw):
    fields=dict(parse_qsl(raw,keep_blank_values=True,strict_parsing=True))
    signature=fields.pop("hash","")
    check="\n".join(f"{k}={v}" for k,v in sorted(fields.items()))
    key=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    if not TOKEN or not hmac.compare_digest(hmac.new(key,check.encode(),hashlib.sha256).hexdigest(),signature): raise ValueError("Invalid authorization")
    if not 0<=time.time()-int(fields["auth_date"])<=3600: raise ValueError("Authorization expired")
    user=json.loads(fields["user"]); uid=str(user["id"])
    with db() as c:
        c.execute("INSERT INTO users VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,username=excluded.username",(uid,user.get("first_name",""),user.get("username",""),int(time.time())))
    return uid
def api(method,body):
    req=urllib.request.Request("https://api.telegram.org/bot"+TOKEN+"/"+method,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=8) as r: out=json.load(r)
    if not out.get("ok"): raise RuntimeError("Telegram API error")
    return out["result"]
def order_valid(row,uid,currency,total):
    return row and row["uid"]==str(uid) and currency=="XTR" and row["amount"]==total
def webhook(data):
    if "pre_checkout_query" in data:
        q=data["pre_checkout_query"]
        with db() as c: row=c.execute("SELECT * FROM orders WHERE id=?",(q["invoice_payload"],)).fetchone()
        ok=bool(LIVE and order_valid(row,q["from"]["id"],q["currency"],q["total_amount"]) and row["status"]=="pending")
        api("answerPreCheckoutQuery",dict(pre_checkout_query_id=q["id"],ok=ok,**({} if ok else {"error_message":"Заказ недоступен"})))
    m=data.get("message",{}); p=m.get("successful_payment")
    if m.get("text","").split(" ")[0].split("@")[0] in ("/paysupport","/terms") and m.get("chat",{}).get("type")=="private":
        api("sendMessage",{"chat_id":m["chat"]["id"],"text":"Поддержка XELLA SHOP: @xevorq. Если возникла проблема с оплатой, сообщите ID заказа. Цифровые услуги и подписки выдаются вручную после подтверждения оплаты. По вопросам исполнения и возврата обращайтесь в поддержку."})
    if p:
        with db() as c:
            row=c.execute("SELECT * FROM orders WHERE id=?",(p["invoice_payload"],)).fetchone()
            if order_valid(row,m["from"]["id"],p["currency"],p["total_amount"]):
                c.execute("UPDATE orders SET status='paid',charge=? WHERE id=? AND status='pending'",(p["telegram_payment_charge_id"],row["id"]))
    return {"ok":True}
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,obj):
        self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Access-Control-Allow-Origin",ORIGIN);self.end_headers();self.wfile.write(json.dumps(obj,ensure_ascii=False).encode())
    def do_OPTIONS(self):
        self.send_response(204);self.send_header("Access-Control-Allow-Origin",ORIGIN);self.send_header("Access-Control-Allow-Methods","POST, OPTIONS");self.send_header("Access-Control-Allow-Headers","Content-Type");self.end_headers()
    def do_GET(self):
        self.send(200,{"ok":True,"payments_enabled":LIVE,"webhook_configured":WEBHOOK_READY,"persistent_database":bool(DATABASE_URL) and DATABASE_READY})
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=65536: return self.send(400,{"error":"Invalid request"})
            data=json.loads(self.rfile.read(n))
            if self.path=="/webhook":
                if not HOOK or not hmac.compare_digest(self.headers.get("X-Telegram-Bot-Api-Secret-Token",""),HOOK): return self.send(403,{"error":"Forbidden"})
                return self.send(200,webhook(data))
            uid=auth(data.get("initData",""))
            if self.path=="/profile":
                with db() as c:
                    user=dict(c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone())
                    orders=[dict(x) for x in c.execute("SELECT id,amount,status,created FROM orders WHERE uid=? ORDER BY created DESC LIMIT 100",(uid,))]
                return self.send(200,{"user":user,"orders":orders,"admin":uid in ADMINS,"enabled":LIVE and WEBHOOK_READY})
            if self.path=="/admin/user":
                if uid not in ADMINS: return self.send(403,{"error":"Forbidden"})
                with db() as c:
                    u=c.execute("SELECT * FROM users WHERE id=?",(str(data.get("id","")),)).fetchone()
                    if not u: return self.send(404,{"error":"Not found"})
                    orders=[dict(x) for x in c.execute("SELECT id,amount,status,created FROM orders WHERE uid=? ORDER BY created DESC LIMIT 100",(u["id"],))]
                return self.send(200,{"user":dict(u),"orders":orders})
            if self.path=="/order/status":
                with db() as c: row=c.execute("SELECT id,amount,status FROM orders WHERE id=? AND uid=?",(str(data.get("id","")),uid)).fetchone()
                return self.send(200,dict(row)) if row else self.send(404,{"error":"Not found"})
            if self.path=="/invoice":
                if not LIVE or not WEBHOOK_READY: return self.send(503,{"error":"Payments disabled"})
                cart=data.get("cart",{}); items={}; total=0
                if not isinstance(cart,dict) or not 1<=len(cart)<=30: raise ValueError("Invalid cart")
                for k,q in cart.items():
                    if type(q)!=int or not 1<=q<=20 or k not in CAT: raise ValueError("Invalid item")
                    price=CAT[k]["stars"]
                    if type(price)!=int or price<1: raise ValueError("Invalid price")
                    items[k]=q;total+=price*q
                if not 1<=total<=100000: raise ValueError("Invalid amount")
                oid=secrets.token_urlsafe(24)
                with db() as c: c.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?)",(oid,uid,json.dumps(items),total,"pending",None,int(time.time())))
                url=api("createInvoiceLink",{"title":"XELLA SHOP","description":"Цифровой заказ. Выдача после подтверждения продавцом.","payload":oid,"provider_token":"","currency":"XTR","prices":[{"label":"Заказ","amount":total}]})
                return self.send(200,{"url":url,"id":oid,"amount":total})
            return self.send(404,{"error":"Not found"})
        except (ValueError,KeyError,TypeError): self.send(400,{"error":"Invalid request or authorization"})
        except Exception: self.send(500,{"error":"Server error"})
WEBHOOK_READY=False
def register_webhook():
    global WEBHOOK_READY
    url=os.environ.get("RENDER_EXTERNAL_URL","").rstrip("/")
    if TOKEN and HOOK and url=="https://xella-shop.onrender.com":
        try:
            WEBHOOK_READY=bool(api("setWebhook",{"url":url+"/webhook","secret_token":HOOK,"allowed_updates":["message","pre_checkout_query"]}))
            print("Webhook configured:",WEBHOOK_READY,flush=True)
        except Exception:
            print("Webhook configuration failed; check environment variables",flush=True)
if __name__=="__main__":
    init_db()
    DATABASE_READY=True
    if LIVE and (not TOKEN or not HOOK or not CAT): raise SystemExit("Missing payment configuration")
    threading.Thread(target=register_webhook,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","8080"))),Handler).serve_forever()
