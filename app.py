import json
from datetime import datetime, timezone
import requests
import streamlit as st

st.set_page_config(page_title="AI 自养计划 · v2.0", page_icon="🤖", layout="wide")
st.title("🤖 AI 自养计划 · v2.0")
st.caption("自动规则策略 + Polymarket 公开数据 + 虚拟交易｜不连接钱包、不发送真实订单")

GAMMA = "https://gamma-api.polymarket.com"
START_CASH = 50.0
TICKET = 1.0
SCAN_SECONDS = 60
MAX_POSITIONS = 5
TAKE_PROFIT = 0.20
STOP_LOSS = 0.10
MAX_HOURS = 72

def now():
    return datetime.now(timezone.utc)

def stamp():
    return now().isoformat()

def number(x, default=0.0):
    try: return float(x)
    except (TypeError, ValueError): return default

def array(x):
    if isinstance(x, list): return x
    if isinstance(x, str):
        try:
            y=json.loads(x)
            return y if isinstance(y,list) else []
        except Exception: return []
    return []

def mid(m):
    return str(m.get("id") or m.get("conditionId") or "")

def title(m):
    return m.get("question") or m.get("title") or "未命名市场"

def yes_price(m):
    p=array(m.get("outcomePrices"))
    if not p: return None
    v=number(p[0], -1)
    return v if 0 < v < 1 else None

def fetch(limit):
    r=requests.get(GAMMA+"/markets",
        params={"active":"true","closed":"false","limit":limit,
                "order":"volume24hr","ascending":"false"},
        timeout=25,headers={"User-Agent":"AI-Survival-PaperBot/2.0"})
    r.raise_for_status()
    d=r.json()
    return d if isinstance(d,list) else d.get("markets",[])

for k,v in {
    "cash":START_CASH,"positions":[],"markets":[],"history":{},
    "last_scan":None,"auto":False,"scan_count":0,"logs":[],"error":None
}.items():
    if k not in st.session_state: st.session_state[k]=v

def opened():
    return [p for p in st.session_state.positions if p["status"]=="OPEN"]

def value(p):
    return p["shares"]*p["mark"]

def equity():
    return st.session_state.cash+sum(value(p) for p in opened())

def close(p, reason):
    proceeds=value(p)
    st.session_state.cash += proceeds
    p["status"]="CLOSED"
    p["closed"]=stamp()
    p["reason"]=reason
    p["pnl"]=proceeds-p["cost"]
    st.session_state.logs.append({"时间":stamp(),"操作":"自动模拟平仓","市场":p["question"],
        "方向":p["side"],"金额":round(proceeds,4),"盈亏":round(p["pnl"],4),"原因":reason})

def scan(limit, threshold, min_volume, min_liquidity):
    markets=fetch(limit)
    old=st.session_state.history.copy()
    new={}
    rows=[]
    for m in markets:
        ident=mid(m); yp=yes_price(m)
        if not ident or yp is None: continue
        vol=number(m.get("volume24hr") or m.get("volume24h"))
        liq=number(m.get("liquidity"))
        prior=old.get(ident)
        change=yp-prior if prior is not None else None
        new[ident]=yp
        rows.append((m,yp,change,vol,liq))
    st.session_state.history=new
    st.session_state.markets=markets
    st.session_state.last_scan=stamp()
    st.session_state.scan_count += 1
    byid={mid(m):yp for m,yp,_,_,_ in rows}
    for p in opened():
        if p["market_id"] in byid:
            yp=byid[p["market_id"]]
            p["mark"]=yp if p["side"]=="YES" else 1-yp
            move=p["mark"]/p["entry"]-1
            age=(now()-datetime.fromisoformat(p["opened"])).total_seconds()/3600
            if move >= TAKE_PROFIT: close(p,"止盈 +20%")
            elif move <= -STOP_LOSS: close(p,"止损 -10%")
            elif age >= MAX_HOURS: close(p,"最长持有 72 小时")
    count=0
    if st.session_state.auto:
        held={p["market_id"] for p in opened()}
        for m,yp,change,vol,liq in rows:
            if len(opened())>=MAX_POSITIONS or st.session_state.cash<TICKET: break
            ident=mid(m)
            if ident in held or change is None or vol<min_volume or liq<min_liquidity: continue
            if change >= threshold and 0.10 <= yp <= 0.90:
                side,entry="YES",yp
            elif change <= -threshold and 0.10 <= 1-yp <= 0.90:
                side,entry="NO",1-yp
            else: continue
            cost=min(TICKET,st.session_state.cash)
            p={"market_id":ident,"question":title(m),"side":side,"entry":entry,
               "mark":entry,"shares":cost/entry,"cost":cost,"status":"OPEN",
               "opened":stamp(),"signal":change}
            st.session_state.cash-=cost
            st.session_state.positions.append(p)
            st.session_state.logs.append({"时间":stamp(),"操作":"自动模拟买入","市场":title(m),
                "方向":side,"金额":round(cost,2),"盈亏":0.0,"原因":f"价格变化 {change:+.2%}"})
            held.add(ident); count+=1
    return count

with st.sidebar:
    st.header("策略设置")
    limit=st.select_slider("每轮扫描市场数",options=[20,50,100,200],value=50)
    threshold=st.slider("触发价格变化阈值",0.01,0.10,0.03,0.01,format="%.0%%")
    min_volume=st.number_input("最低 24h 成交量 ($)",min_value=0.0,value=1000.0,step=500.0)
    min_liquidity=st.number_input("最低流动性 ($)",min_value=0.0,value=1000.0,step=500.0)
    st.caption("YES 价格两次扫描间上涨达到阈值→模拟买 YES；下跌达到阈值→模拟买 NO。首次扫描只建立基准。")
    st.metric("虚拟现金",f"${st.session_state.cash:.2f}")
    st.metric("持仓市值",f"${sum(value(p) for p in opened()):.2f}")
    st.metric("账户净值",f"${equity():.2f}")
    if st.button("重置模拟账户",use_container_width=True):
        for k in ["cash","positions","markets","history","last_scan","auto","scan_count","logs","error"]:
            st.session_state.pop(k,None)
        st.rerun()

a,b,c=st.columns(3)
a.metric("账户净值",f"${equity():.2f}")
b.metric("当前持仓",len(opened()))
c.metric("累计扫描",st.session_state.scan_count)
x,y=st.columns(2)
with x:
    label="⏸ 暂停自动模拟交易" if st.session_state.auto else "▶ 开始自动模拟交易"
    if st.button(label,use_container_width=True):
        st.session_state.auto=not st.session_state.auto
        st.rerun()
with y:
    if st.button("🔄 立即扫描一次",use_container_width=True):
        try:
            n=scan(limit,threshold,min_volume,min_liquidity)
            st.success(f"扫描完成，本轮新增模拟持仓 {n} 笔。")
        except Exception as e:
            st.session_state.error=str(e)
if st.session_state.error: st.error(st.session_state.error)
if st.session_state.last_scan: st.caption("最近扫描（UTC）："+st.session_state.last_scan)

@st.fragment(run_every=f"{SCAN_SECONDS}s" if st.session_state.auto else None)
def auto_runner():
    if not st.session_state.auto:
        st.info("自动模拟交易已暂停。")
        return
    try:
        n=scan(limit,threshold,min_volume,min_liquidity)
        st.success(f"自动扫描运行中：本轮新增模拟持仓 {n} 笔；约每 {SCAN_SECONDS} 秒扫描。")
    except Exception as e:
        st.error(f"自动扫描失败：{e}")
auto_runner()

st.subheader("市场观察")
market_rows=[]
for m in st.session_state.markets:
    yp=yes_price(m)
    if yp is not None:
        market_rows.append({"市场":title(m),"YES 指示价":round(yp,4),"NO 指示价":round(1-yp,4),
            "24h 成交量($)":round(number(m.get("volume24hr") or m.get("volume24h")),2),
            "流动性($)":round(number(m.get("liquidity")),2),"结束时间":m.get("endDate") or ""})
if market_rows: st.dataframe(market_rows,use_container_width=True,hide_index=True)
else: st.info("暂无市场数据。请先扫描或开启自动模拟交易。")

st.subheader("虚拟持仓")
pos_rows=[]
for i,p in enumerate(st.session_state.positions,1):
    pnl=value(p)-p["cost"] if p["status"]=="OPEN" else p.get("pnl",0)
    pos_rows.append({"序号":i,"状态":p["status"],"方向":p["side"],"市场":p["question"],
        "投入($)":round(p["cost"],2),"入场价":round(p["entry"],4),"当前价":round(p["mark"],4),
        "盈亏($)":round(pnl,2),"平仓原因":p.get("reason","")})
if pos_rows: st.dataframe(pos_rows,use_container_width=True,hide_index=True)
else: st.caption("目前没有虚拟持仓。")

st.subheader("交易记录")
if st.session_state.logs: st.dataframe(list(reversed(st.session_state.logs)),use_container_width=True,hide_index=True)
else: st.caption("尚无交易记录。")

st.divider()
st.subheader("规则与限制")
st.markdown("""
- 虚拟本金 $50；每笔最多 $1（初始本金的 2%）；最多同时持有 5 个市场。
- 止盈 +20%，止损 -10%，最长持有 72 小时。
- 这是价格动量规则，不是 AI 概率预测，也不代表策略有正收益。
- 使用市场指示价格估值，未计手续费、滑点、价差及成交限制。
- 自动扫描约每 60 秒运行，但仅在网页打开、会话活跃时运行；锁屏或休眠后不保证继续。
- 数据保存在当前 Streamlit 会话内；重启或会话变化可能丢失。
- 不连接钱包、不保存私钥、不发送真实订单。
""")
st.caption("仅供研究与模拟，不构成投资建议。")
