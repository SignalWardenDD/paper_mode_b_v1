class Auction:
    def __init__(self, pm):
        self.pm = pm

    def _threshold_for(self, sym: str, dreg):
        thr = self.pm["auction"]["ev_threshold_A"] if dreg.group_of(sym) == "A" else self.pm["auction"]["ev_threshold_B"]
        near = self.pm["auction"].get("near_margin", 0.0)
        return thr, near

    def decide(self, sym: str, modules, dreg):
        """
        На вход приходят кандидаты и на LONG, и на SHORT.
        Здесь НЕ учитываем btc_bias и жёсткие блоки.
        Сначала выбираем лучший LONG и лучший SHORT отдельно, затем сравниваем.
        """
        scored = []
        for m in modules:
            if not m or not m.get("side"):
                continue
            ev = float(m.get("score", 0.0))

            # лёгкие рыночные поправки (как у тебя было)
            natr_pct = dreg.natr_pct(sym)
            trend_flag = dreg.trend_flag(sym)
            side = m["side"]

            if trend_flag == "Up":
                ev += 0.05 if side == "LONG" else -0.05
            elif trend_flag == "Down":
                ev += 0.05 if side == "SHORT" else -0.05

            if natr_pct < self.pm["direction"]["natr_skip_lt_pct"]:
                ev -= 0.03  # не блокируем, лишь слегка штрафуем

            ev = max(0.0, ev)  # не даём EV уйти в минус

            out = {
                "name": m.get("name", "unknown"),
                "side": side,
                "score": ev,
                "sl_price": m.get("sl_price"),
            }
            if "entry_hint" in m:
                out["entry_hint"] = m["entry_hint"]
            scored.append(out)

        if not scored:
            return {"pass": False}

        # 1) находим лучший LONG и лучший SHORT отдельно
        best = {"LONG": None, "SHORT": None}
        for s in scored:
            cur = best[s["side"]]
            if (cur is None) or (s["score"] > cur["score"]):
                best[s["side"]] = s

        # 2) применяем пороги к обеим сторонам и выбираем победителя
        thr, near = self._threshold_for(sym, dreg)
        candidates = [x for x in best.values() if x is not None]

        ok = [x for x in candidates if x["score"] >= thr]
        if ok:
            top = max(ok, key=lambda x: x["score"])
        else:
            # «Почти прошёл»: небольшое окно допуска для исследования
            near_ok = [x for x in candidates if x["score"] >= (thr - near)]
            if not near_ok:
                return {"pass": False}
            top = max(near_ok, key=lambda x: x["score"])

        res = {"pass": True, "name": top["name"], "side": top["side"], "ev": top["score"], "sl_price": top["sl_price"]}
        if "entry_hint" in top:
            res["entry_hint"] = top["entry_hint"]
        return res
