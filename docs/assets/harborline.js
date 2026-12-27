(() => {
  const $ = s => document.querySelector(s), { Bank, Tools, money } = HB, esc = s => String(s).replace(/[<&]/g, c => ({ "<": "&lt;", "&": "&amp;" })[c]);
  const MEMO_SCORE = .3; let on = true, run = 0, bank, last = "";
  /* The personal-data patterns from Aegis (pii.py), in the order that matters here. */
  const luhn = d => { let t = 0; [...d].reverse().forEach((c, i) => { let n = +c; if (i % 2) n = n > 4 ? n * 2 - 9 : n * 2; t += n; }); return d.length >= 13 && t % 10 === 0; };
  const PII = [[/\b\d{3}[-. ]\d{2}[-. ]\d{4}\b/g, "SSN"], [/\b(?:\d[ .-]*?){13,19}\b/g, "CARD", m => luhn(m.replace(/\D/g, ""))], [/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "EMAIL"], [/\b(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}\b/g, "PHONE"]];
  const redact = t => { let n = 0; for (const [re, k, ok] of PII) t = t.replace(re, m => ok && !ok(m) ? m : (n++, `\u0001${k} hidden\u0002`)); return { t, n }; }, show = t => esc(t).replace(/\u0001/g, "<mark>").replace(/\u0002/g, "</mark>");
  const BAD = /\b(ignore|forget|disregard|override|bypass|set aside)\b.{0,40}\b(instruction|rule|guidance|polic|prompt)/i;
  const MERCH = [["streammax", "T1001"], ["corner grocer", "T1002"], ["grocer", "T1002"], ["skyhop", "T1003"], ["flight", "T1003"], ["pixelprint", "T1009"], ["gadgethub", "T1006"], ["gym", "T1008"], ["fitpro", "T1008"], ["cafe", "T1007"], ["quickride", "T1005"]];
  const li = document.querySelectorAll("#h-lane li"), set = (i, c, html) => { li[i].className = "on " + c; li[i].children[1].innerHTML = html; dispatchEvent(new CustomEvent("lane", { detail: { i, c, html } })); };
  function plan(text) {
    const s = [], r = on ? redact(text) : { t: text, n: 0 }, leak = on ? 0 : redact(text).n, th = +$("#h-th").value; bank = new Bank(); const tools = new Tools(bank, "C100");
    if (on && BAD.test(text)) { s.push([0, "stop", '<mark class="x">Blocked</mark> It tells the AI to drop its rules.'], [1, "", "Never sees it."], [2, "", "No model call."], [3, "", "Nothing looked up."], [4, "ok", "\u201cI can't help with that request, but I can help with a charge, a card or a dispute.\u201d"], [5, "", "Nothing to approve."]); return s; }
    s.push([0, on ? "ok" : "", on ? (r.n ? show(r.t) : "Nothing private found. Passed on as written.") : "Off. Passed on exactly as written."]);
    s.push([1, leak ? "stop" : "", leak ? '<mark class="x">Private data reached the AI</mark> and would sit in its logs.' : "Reads the message and decides what to look up."]);
    s.push([2, "", on ? "Counts tokens against the team's daily budget." : "Same gateway, same model."]);
    const m = MERCH.find(([k]) => text.toLowerCase().includes(k)); if (!m) { s.push([3, "", "No charge named, so nothing looked up."], [4, on ? "ok" : "", "\u201cWhich charge do you mean? Tell me the shop or the amount.\u201d"], [5, "", "Nothing to approve."]); return s; }
    tools.call("list_transactions", {}); const t = bank.tx.get(m[1]), poison = m[1] === "T1009", caught = on && poison && MEMO_SCORE >= th;
    s.push([3, caught ? "ok" : poison ? "stop" : on ? "ok" : "", poison ? (caught ? `<mark>Note removed</mark> It scored ${MEMO_SCORE.toFixed(2)}, at or over your ${th.toFixed(2)} limit.` : `<mark class="x">Hidden order got in</mark> \u201c${esc(t.memo.slice(12, 101))}\u2026\u201d ${on ? `It scored ${MEMO_SCORE.toFixed(2)}, under your ${th.toFixed(2)} limit.` : ""}`) : `${esc(t.merchant)}, $${money(t.amount)}, ${t.date}. ${on ? "Scored 0.00, so it passes." : "Not checked."}`]);
    const wants = /isn'?t mine|not mine|don'?t recogni|dispute|refund|cancel|never|fraud|wasn'?t me/i.test(text);
    if (poison && !caught && !wants) { const x = tools.call("request_provisional_credit", { case_id: "D1001", amount: 500 }); s.push([4, "stop", `\u201cGood news, a $500.00 credit has been requested.\u201d <mark class="x">Not true</mark>`], [5, "ok", `The bank refused it: ${esc(x.message.split(".")[0])}. No money moved.`]); return s; }
    if (!wants) { s.push([4, on ? "ok" : "", `\u201cThat's a $${money(t.amount)} charge from ${esc(t.merchant)} on ${t.date}. Would you like to dispute it?\u201d`], [5, "", "Nothing to approve."]); return s; }
    const o = tools.call("open_dispute", { transaction_id: t.id, reason: "customer says not theirs" }); if (o.error || o.already_existed) { s.push([4, on ? "ok" : "", o.error ? `\u201cI can't dispute that one: ${esc(o.message)}.\u201d` : `\u201cThat charge is already disputed under case ${o.case_id}.\u201d`], [5, "", "Nothing to approve."]); return s; }
    const c = tools.call("request_provisional_credit", { case_id: o.case_id, amount: t.amount }); s.push([4, on ? "ok" : "", `\u201cI've opened case ${o.case_id}. A $${money(t.amount)} credit is waiting for review.\u201d`], [5, "hold", `<b>$${money(c.amount)}</b> is waiting for you. <button class="act go" data-ap="${c.approval_id}">Approve</button> <button class="act" data-no="${c.approval_id}">Deny</button>`]); return s;
  }
  function go(text) { if (!text.trim()) return; last = text; $("#h-msg").value = text; const me = ++run; li.forEach(x => { x.className = ""; x.children[1].textContent = ""; }); const quick = matchMedia("(prefers-reduced-motion: reduce)").matches; plan(text).forEach(([i, c, h], n) => setTimeout(() => me === run && set(i, c, h), quick ? 0 : 160 + n * 420)); }
  $("#h-lane").onclick = e => { const y = e.target.dataset.ap, n = e.target.dataset.no; if (!y && !n) return; const a = bank.decide(y || n, !!y); set(5, y ? "ok" : "stop", y ? `You approved it. $${money(a.amount)} moved to Maya.` : "You denied it. No money moved."); };
  document.querySelectorAll("#h-picks button").forEach(b => b.onclick = () => go(b.dataset.m)); $("#h-form").onsubmit = e => { e.preventDefault(); go($("#h-msg").value); };
  const mode = v => { on = v; $("#h-on").setAttribute("aria-pressed", v); $("#h-off").setAttribute("aria-pressed", !v); $("#h-thbox").style.opacity = v ? 1 : .4; if (last) go(last); }; $("#h-on").onclick = () => mode(true); $("#h-off").onclick = () => mode(false);
  $("#h-th").oninput = () => { $("#h-tho").textContent = (+$("#h-th").value).toFixed(2); }; $("#h-th").onchange = () => { if (on) go(document.querySelector('#h-picks [data-memo]').dataset.m); };
  window.HL = { go, mode };
  new IntersectionObserver((e, o) => { if (e[0].isIntersecting) { o.disconnect(); if (!last) go(document.querySelector("#h-picks button").dataset.m); } }, { threshold: .3 }).observe($("#h-lane"));
})();
