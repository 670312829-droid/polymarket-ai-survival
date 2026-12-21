import streamlit as st
import requests, json, time
from datetime import datetime, timezone

st.set_page_config(page_title="AI 自养计划 · 模拟盘", page_icon="🤖", layout="wide")
st.title("🤖 AI 自养计划")
st.caption("iPhone 网页版 · Polymarket 公开数据观察 + 虚拟交易 | 不连接钱包、不发送真实订单")

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"

if "bankroll" not in st.session_state:
    st.session_state.bankroll = 50.0
if "positions" not in st.session_state:
    st.session_state.positions = []
if "snapshots" not in st.session_state:
    st.session_state.snapshots = {}
if "scan_time" not in st.session_state:
    st.session_state.scan_time = None
if "markets" not in st.session_state:
    st.session_state.markets = []

def arr(v):
    if isinstance(v, list): return v
    if isinstance(v, str):
        try: return json.loads(v)
        except Exception: return []
    return []

def num(v, default=0.0):
    try: return float(v)
    except Exception: return default

def scan_markets(limit):
    r = requests.get(
        GAMMA + "/markets",
        params={"active":"true", "closed":"false", "limit":limit,
                "order":"volume24hr", "ascending":"false"},
        timeout=25,
        headers={"User-Agent":"AI-Survival-PaperBot/0.1"}
    )
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else data.get("markets", [])

def top_of_book(token):
    try:
        r = requests.get(CLOB + "/book", params={"token_id":token}, timeout=12)
        if r.status_code != 200: return None, None
        d = r.json()
        bids = d.get("bids", [])
        asks = d.get("asks", [])
        bid = max([num(x.get("price")) for x in bids], default=None)
        ask = min([num(x.get("price")) for x in asks], default=None)
        return bid, ask
    except Exception:
        return None, None

def market_price(m):
    prices = arr(m.get("outcomePrices"))
    return num(prices[0], None) if prices else None

def open_cost():
    return sum(p["cost"] for p in st.session_state.positions if p["status"] == "OPEN")

def portfolio_value():
    value = st.session_state.bankroll - open_cost()
    for p in st.session_state.positions:
        if p["status"] == "OPEN":
            value += p["shares"] * p["last_mark"]
    return value

with st.sidebar:
    st.header("控制面板")
    limit = st.select_slider("扫描市场数量", options=[20, 50, 100, 200], value=50)
    st.caption("公开市场数据，无需 API Key。每次点击才刷新，不会在后台持续运行。")
    if st.button("🔄 扫描 / 刷新市场", use_container_width=True):
        try:
            fresh = scan_markets(limit)
            old = st.session_state.snapshots
            now = datetime.now(timezone.utc).isoformat()
            for m in fresh:
                mid = str(m.get("id", ""))
                p = market_price(m)
                if mid and p is not None:
                    prev = old.get(mid, {}).get("price")
                    st.session_state.snapshots[mid] = {
                        "price": p, "previous": prev if prev is not None else p,
                        "time": now
                    }
            st.session_state.markets = fresh
            st.session_state.scan_time = now
            st.success(f"已读取 {len(fresh)} 个市场")
        except Exception as e:
            st.error(f"读取失败：{e}")

    st.divider()
    st.metric("模拟初始资金", f"${st.session_state.bankroll:.2f}")
    st.metric("可用现金", f"${st.session_state.bankroll-open_cost():.2f}")
    st.metric("持仓成本", f"${open_cost():.2f}")

if st.session_state.scan_time:
    st.caption("最近扫描时间（UTC）：" + st.session_state.scan_time)
else:
    st.info("先点击左侧「扫描 / 刷新市场」，读取当前公开市场数据。")

markets = st.session_state.markets
if markets:
    rows = []
    for m in markets:
        q = m.get("question") or m.get("title") or "未命名市场"
        mid = str(m.get("id", ""))
        p = market_price(m)
        snap = st.session_state.snapshots.get(mid, {})
        prev = snap.get("previous", p)
        delta = (p-prev) if p is not None and prev is not None else 0
        vol = num(m.get("volume24hr") or m.get("volume24h"))
        liq = num(m.get("liquidity"))
        rows.append({"市场":q, "ID":mid, "YES概率":p, "24h成交量":vol,
                     "流动性":liq, "本轮价格变化":delta,
                     "结束时间":m.get("endDate") or ""})
    st.subheader("市场观察")
    st.caption("本轮价格变化仅在同一浏览器会话的前后两次扫描间比较；首次扫描没有历史信号。")
    st.dataframe(rows, use_container_width=True, hide_index=True)

    st.subheader("模拟交易")
    labels = {f'{(m.get("question") or m.get("title") or "Market")[:100]}  | ID {m.get("id")}': m for m in markets}
    selected_label = st.selectbox("选择市场", list(labels.keys()))
    chosen = labels[selected_label]
    mid = str(chosen.get("id"))
    prices = arr(chosen.get("outcomePrices"))
    yes_mark = num(prices[0], 0.5) if len(prices)>0 else 0.5
    no_mark = num(prices[1], 1-yes_mark) if len(prices)>1 else 1-yes_mark

    col1, col2 = st.columns(2)
    with col1:
        st.metric("市场 YES 指示概率", f"{yes_mark:.1%}")
        st.metric("市场 NO 指示概率", f"{no_mark:.1%}")
    with col2:
        st.write("**模拟规则说明**")
        st.write("需要你输入独立估计概率。机器人不会把市场赔率误当成自己的预测，也不会自动宣称存在套利。")

    side = st.radio("模拟方向", ["YES", "NO"], horizontal=True)
    fair_yes = st.slider("你对 YES 的独立概率估计", 0.01, 0.99, float(min(max(yes_mark,0.01),0.99)), 0.01)
    fair = fair_yes if side == "YES" else 1-fair_yes
    mark = yes_mark if side == "YES" else no_mark
    edge = fair - mark
    amount = st.number_input("模拟投入金额（美元）", min_value=1.0, max_value=50.0, value=1.0, step=1.0)
    max_allowed = min( st.session_state.bankroll * 0.02, st.session_state.bankroll-open_cost())
    st.write(f"估计优势（fair probability - market price）：**{edge:+.1%}**")
    st.write(f"单笔风险上限（初始资金的 2%）：**${max_allowed:.2f}**")
    if edge <= 0:
        st.warning("按你输入的概率，这笔模拟交易没有正向优势。")
    elif amount > max_allowed:
        st.warning("投入超过单笔风险上限。请降低金额。")
    else:
        st.success("满足当前模拟筛选条件。注意：概率估计由你输入，尚未经过模型校准。")
    if st.button("记入虚拟持仓", disabled=(edge <= 0 or amount > max_allowed or amount > st.session_state.bankroll-open_cost())):
        shares = amount / mark if mark > 0 else 0
        st.session_state.positions.append({
            "market_id":mid, "question":chosen.get("question") or chosen.get("title") or "",
            "side":side, "entry":mark, "shares":shares, "cost":amount,
            "fair":fair, "edge":edge, "last_mark":mark, "status":"OPEN",
            "opened":datetime.now(timezone.utc).isoformat()
        })
        st.success("已建立虚拟持仓；没有发送真实订单。")

st.divider()
st.subheader("虚拟账户")
st.metric("按最近标记价估算的账户价值", f"${portfolio_value():.2f}")
if st.session_state.positions:
    pos_rows = []
    for i,p in enumerate(st.session_state.positions):
        pnl = p["shares"]*p["last_mark"]-p["cost"]
        pos_rows.append({"序号":i+1,"状态":p["status"],"方向":p["side"],
                         "市场":p["question"],"成本":round(p["cost"],2),
                         "入场价":round(p["entry"],4),"当前标记价":round(p["last_mark"],4),
                         "未实现/已实现盈亏":round(pnl,2),"入场优势":round(p["edge"],4)})
    st.dataframe(pos_rows, use_container_width=True, hide_index=True)
    open_ids = [i for i,p in enumerate(st.session_state.positions) if p["status"]=="OPEN"]
    if open_ids:
        idx = st.selectbox("选择要更新/平仓的持仓", open_ids, format_func=lambda i: f"#{i+1} {st.session_state.positions[i]['side']} · {st.session_state.positions[i]['question'][:55]}")
        p = st.session_state.positions[idx]
        mark_now = st.number_input("当前估值价格（0.01–0.99）", min_value=0.01, max_value=0.99, value=float(p["last_mark"]), step=0.01)
        a,b = st.columns(2)
        if a.button("更新标记价"):
            p["last_mark"] = mark_now
            st.rerun()
        if b.button("模拟平仓"):
            p["last_mark"] = mark_now
            p["status"] = "CLOSED"
            st.rerun()
else:
    st.caption("目前没有虚拟持仓。")

st.divider()
st.subheader("当前版本边界")
st.markdown("""
- 仅读取公开市场信息；没有钱包连接、私钥、API 交易凭证或真实下单功能。
- 目前还没有 Grok/X 舆情分析，也没有独立概率模型；概率由使用者手动输入。
- 价格、成交量和流动性是市场指标，不等于未来结果。
- 页面不会在 iPhone 锁屏后持续运行；需要你手动刷新。
- 模拟账户数据保存在当前网页会话，部署重启或会话变化后可能丢失。正式回测前需增加持久化存储。
""")
st.caption("仅供研究与模拟。模拟结果不代表真实成交、可实现收益或未来表现。")
