from flask import Flask, jsonify, render_template_string
import socket, threading, webbrowser, time

def find_free_port(start_port=7755, max_attempts=10):
    for port in range(start_port, start_port + max_attempts):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('127.0.0.1', port))
                return port
        except OSError:
            continue
    return None

def run_dashboard(portfolio, broker=None, port: int = 7755, auto_open: bool = True):
    app = Flask(__name__)

    def calc_upnl_usdt(pos):
        last = broker.last_trade(pos.symbol)
        if broker is None:
            return 0.0
        try:
            last = broker.last_trade(pos.symbol)
        except Exception:
            last = None
        if last is None or pos.qty <= 0:
            return 0.0
        if pos.side == "LONG":
            gross = (last - pos.entry) * pos.qty
        else:
            gross = (pos.entry - last) * pos.qty
        est_close_fee = (last * pos.qty) * portfolio.costs["fee_close"]
        return gross - est_close_fee

    @app.get("/")
    def index():
        html = """
        <!doctype html>
        <html><head><meta charset='utf-8'><title>PaperMode Dashboard</title>
        <style>body{font-family:system-ui;margin:20px;background:#0b0f14;color:#e7eef7}
        a,button{color:#cfe6ff}
        .tabs{display:flex;gap:12px;margin-bottom:12px}
        .tab{padding:8px 12px;background:#162433;border-radius:10px;cursor:pointer}
        table{border-collapse:collapse;width:100%} td,th{border:1px solid #223444;padding:8px}
        th{background:#162433}
        .grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
        .card{background:#101926;border:1px solid #223444;border-radius:12px;padding:12px}
        </style></head>
        <body>
        <h2>PaperMode Variant B – Dashboard</h2>
        <div class="tabs">
          <div class="tab" onclick="show('positions')">Positions</div>
          <div class="tab" onclick="show('stats')">Stats</div>
          <div class="tab" onclick="show('bydir')">By Direction</div>
          <div class="tab" onclick="show('bysym')">By Symbol</div>
          <div class="tab" onclick="show('trades')">Trade History</div>
          <div class="tab" onclick="show('logs')">Logs</div>
        </div>
        <div id="content"></div>
        <script>
        let active='positions';
        let renderSeq=0;
        let loopTimer=null;
        let isRendering=false;

        function show(x){
          active=x;
          if(loopTimer){ clearTimeout(loopTimer); loopTimer=null; }
          render();
        }

        async function api(p){
          const r = await fetch(p);
          if(!r.ok) throw new Error('status '+r.status);
          return r.json();
        }

        async function render(){
          if(isRendering) return; isRendering=true;
          const seq=++renderSeq; const tab=active;
          try{
            if(tab==='positions'){
              const data = await api('/api/positions');
              if(seq!==renderSeq || tab!==active) return;
              const rows = data.map(p=>`<tr><td>${p.symbol}</td><td>${p.side}</td><td>${p.entry.toFixed(6)}</td><td>${p.sl.toFixed(6)}</td><td>${p.tp1_hit}</td><td>${p.tp2_hit}</td><td>${p.qty.toFixed(6)}</td><td>${p.upnl_usdt.toFixed(4)}</td><td>${p.opened_at}</td></tr>`).join('');
              document.getElementById('content').innerHTML = `<div class='card'><table><thead><tr><th>Symbol</th><th>Side</th><th>Entry</th><th>SL</th><th>TP1</th><th>TP2</th><th>Qty</th><th>uPNL (USDT)</th><th>Opened</th></tr></thead><tbody>${rows}</tbody></table></div>`;
            } else if(tab==='stats'){
              const s = await api('/api/stats');
              if(seq!==renderSeq || tab!==active) return;
              document.getElementById('content').innerHTML = `<div class='grid'>
                <div class='card'><h3>Total</h3><p>Trades: ${s.trades}</p><p>Wins: ${s.wins} / Losses: ${s.losses}</p><p>Winrate: ${s.winrate.toFixed(1)}%</p><p>PF: ${s.pf.toFixed(2)}</p><p>PNL: ${s.pnl_usdt.toFixed(2)} USDT</p></div>
              </div>`;
            } else if(tab==='bydir'){
              const d = await api('/api/by_direction');
              if(seq!==renderSeq || tab!==active) return;
              const rows = Object.entries(d).map(([k,v])=>`<tr><td>${k}</td><td>${v.trades}</td><td>${(v.pf||0).toFixed(2)}</td><td>${(v.pnl_usdt||0).toFixed(2)}</td></tr>`).join('');
              document.getElementById('content').innerHTML = `<div class='card'><table><thead><tr><th>Side</th><th>Trades</th><th>PF</th><th>PNL</th></tr></thead><tbody>${rows}</tbody></table></div>`
            } else if(tab==='bysym'){
              const d = await api('/api/by_symbol');
              if(seq!==renderSeq || tab!==active) return;
              const rows = Object.entries(d).map(([k,v])=>`<tr><td>${k}</td><td>${v.trades}</td><td>${(v.pf||0).toFixed(2)}</td><td>${(v.pnl_usdt||0).toFixed(2)}</td></tr>`).join('');
              document.getElementById('content').innerHTML = `<div class='card'><table><thead><tr><th>Symbol</th><th>Trades</th><th>PF</th><th>PNL</th></tr></thead><tbody>${rows}</tbody></table></div>`
            } else if(tab==='trades'){
              const t = await api('/api/trades');
              if(seq!==renderSeq || tab!==active) return;
              const rows = t.map(x=>`<tr><td>${x.time}</td><td>${x.symbol}</td><td>${x.side}</td><td>${x.type}</td><td>${x.qty_closed.toFixed(6)}</td><td>${x.price.toFixed(6)}</td><td>${x.R.toFixed(2)}</td><td>${x.pnl_usdt.toFixed(4)}</td><td>${x.reason}</td></tr>`).join('');
              document.getElementById('content').innerHTML = `<div class='card'><table><thead><tr><th>Time</th><th>Symbol</th><th>Side</th><th>Type</th><th>Qty</th><th>Price</th><th>R</th><th>PNL</th><th>Reason</th></tr></thead><tbody>${rows}</tbody></table></div>`
            } else if(tab==='logs'){
              const logs = await api('/api/logs');
              if(seq!==renderSeq || tab!==active) return;
              document.getElementById('content').innerHTML = `<div class='card'><pre>${logs.join('\\n')}</pre></div>`
            }
          } catch(e) {
            // ignore errors, keep UI stable
          } finally {
            isRendering=false;
            if(!loopTimer){ loopTimer=setTimeout(()=>{ loopTimer=null; render(); }, 2000); }
          }
        }

        // initial kick
        render();
        </script>
        </body></html>
        """
        return render_template_string(html)

    @app.get("/api/positions")
    def api_positions():
        items = []
        for p in portfolio.all_positions():
            items.append({
                "symbol": p.symbol,
                "side": p.side,
                "entry": float(p.entry),
                "sl": float(p.sl),
                "tp1_hit": bool(p.tp1_hit),
                "tp2_hit": bool(p.tp2_hit),
                "qty": float(p.qty),
                "upnl_usdt": float(calc_upnl_usdt(p)),
                "opened_at": p.opened_at.isoformat()
            })
        return jsonify(items)

    @app.get("/api/stats")
    def api_stats():
        return jsonify(portfolio.stats_total())

    @app.get("/api/by_direction")
    def api_by_dir():
        return jsonify(portfolio.stats_by_direction())

    @app.get("/api/by_symbol")
    def api_by_sym():
        return jsonify(portfolio.stats_by_symbol())

    @app.get("/api/trades")
    def api_trades():
        return jsonify(portfolio.trade_history())

    @app.get("/api/logs")
    def api_logs():
        return jsonify(portfolio.get_logs())

    from waitress import serve
    # choose port
    free = find_free_port(port, 10)
    if free is None:
        print("❌ Не удалось найти свободный порт для дашборда")
        return
    url = f"http://127.0.0.1:{free}"
    print(f"🌐 Дашборд: {url}")
    if auto_open:
        threading.Thread(target=lambda: (time.sleep(1), webbrowser.open(url)), daemon=True).start()
    serve(app, host="127.0.0.1", port=free)