const $ = (id) => document.getElementById(id);
const money = (x) =>
  "¥" + x.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
const signed = (n) => (n > 0 ? "+" : "") + (n / 100).toLocaleString("zh-CN");
const options = () => ({ days: +$("days").value, budget: currentBudget });
let currentBudget = 20000,
  board,
  serial = 0,
  timer;
const dialog = document.querySelector("dialog");
const states = {
  pending: "待审批",
  approved: "在途",
  received: "已收货",
  rejected: "已驳回",
};

function notify(message) {
  clearTimeout(timer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 3800);
}
async function post(path, payload) {
  const response = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok)
    throw Error(typeof data.detail === "string" ? data.detail : "请检查输入");
  return data;
}
function navigate() {
  const pages = ["overview", "inventory", "buy"];
  const current = pages.includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : pages[0];
  pages.forEach((id, i) => {
    $(id).hidden = id !== current;
    const link = document.querySelector('a[href="#' + id + '"]');
    link.classList.toggle("active", id === current);
    if (id === current) {
      document.querySelector("h1").textContent = link.textContent;
      document.querySelector("#heading small").textContent =
        "OPERATIONS  /  0" + (i + 1);
    }
  });
  window.scrollTo(0, 0);
}
function plot(trend, n) {
  const v = Object.values(trend).map((x) => x / 100),
    dates = Object.keys(trend).slice(n);
  const ceiling = Math.ceil(Math.max(...v) / 4000) * 4000;
  const x = (i) => 57 + (i * 555) / (n - 1),
    y = (a) => 208 - (184 * a) / ceiling;
  const line = (arr) => arr.map((a, i) => [x(i), y(a)].join(",")).join(" ");
  const now = line(v.slice(n));
  let svg =
    '<defs><linearGradient id="mint" x2="0" y2="1"><stop stop-color="#63c99e" stop-opacity=".38"/><stop offset="1" stop-color="#63c99e" stop-opacity=".02"/></linearGradient></defs>';
  for (let i = 0; i <= 4; i++) {
    const a = (ceiling * i) / 4;
    svg +=
      '<path d="M57 ' +
      y(a) +
      ' H615" stroke="#e8eeeb"/><text x="0" y="' +
      (y(a) + 5) +
      '">' +
      a / 1000 +
      "k</text>";
  }
  svg +=
    '<polygon points="57,208 ' +
    now +
    ' 612,208" fill="url(#mint)"/><polyline points="' +
    line(v.slice(0, n)) +
    '" fill="none" stroke="#adbfb7" stroke-width="2.6" stroke-dasharray="6 6"/><polyline points="' +
    now +
    '" fill="none" stroke="#168262" stroke-width="3.4" stroke-linejoin="round"/>';
  dates.forEach((d, i) => {
    if (i % Math.ceil(n / 7) === 0)
      svg +=
        '<text text-anchor="middle" x="' +
        x(i) +
        '" y="237">' +
        d.slice(5).replace("-", "/") +
        "</text>";
    svg +=
      '<circle cx="' +
      x(i) +
      '" cy="' +
      y(v[i + n]) +
      '" r="4" fill="#167458" stroke="white"><title>' +
      d +
      " " +
      money(v[i + n]) +
      " / 上期 " +
      money(v[i]) +
      "</title></circle>";
  });
  $("chart").innerHTML =
    '<svg role="img" aria-label="本期和上期每日净销售额" viewBox="0 0 642 250">' +
    svg +
    "</svg>";
}
function table(head, rows) {
  return (
    "<table><thead><tr>" +
    head.map((t) => "<th>" + t + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r) => "<tr>" + r.map((t) => "<td>" + t + "</td>").join("") + "</tr>",
      )
      .join("") +
    "</tbody></table>"
  );
}
function render() {
  const { sales: s, stock, plan, plans } = board;
  $("mode").textContent = board.model ? "模型路由已配置" : "本地规则";
  $("date").textContent = "截至 " + board.end;
  const cards = [
    ["净销售额", "net"],
    ["支付订单", "orders"],
    ["成功退款额", "refunds"],
  ];
  $("stats").innerHTML =
    cards
      .map(([name, key]) => {
        const a = s.current[key],
          b = s.previous[key],
          d = (a / b - 1) * 100;
        return (
          "<article>" +
          name +
          "<b>" +
          (key === "orders" ? a.toLocaleString() : money(a / 100)) +
          '</b><span class="' +
          (d >= 0 === (key === "refunds") ? "loss" : "gain") +
          '">' +
          (d > 0 ? "↗ " : "↘ ") +
          Math.abs(d).toFixed(1) +
          "%</span>　较上期</article>"
        );
      })
      .join("") +
    '<article><a href="#inventory">交期内缺货风险<b>' +
    stock.filter((p) => p.urgent).length +
    " / " +
    stock.length +
    '</b><span class="loss">仅按现货</span>　查看库存 →</a></article>';
  plot(s.trend, options().days);
  const sorted = s.changes
    .slice()
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  const bars = sorted.map(
    ([name, k]) =>
      '<div><div class="row">' +
      name +
      '<b class="' +
      (k < 0 ? "loss" : "gain") +
      '">' +
      signed(k) +
      '</b></div><div class="track"><div style="width:' +
      100 * Math.abs(k / (sorted[0][1] || 1)) +
      "%;background:" +
      (k < 0 ? "#da855a" : "#3d9e81") +
      '"></div></div></div>',
  );
  $("change").innerHTML = bars.slice(0, 4).join("");
  $("all").innerHTML = bars.slice(4).join("");
  $("stock").innerHTML = table(
    [
      "商品 ↗",
      "现货",
      "在途",
      "日均预测",
      "交期 / 天",
      "可售天数",
      "目标库存",
      "缺口",
      "选用方法",
    ],
    stock.map((p, i) => [
      '<button class="link" onclick="explain(' +
        i +
        ')">' +
        p.name +
        "</button>",
      p.available,
      p.inbound,
      p.daily,
      p.lead,
      '<b class="' +
        (p.urgent ? "loss" : "gain") +
        '">' +
        (p.cover ?? "—") +
        "</b>",
      p.target,
      p.gap,
      p.model === "weekday" ? "上周同期" : "14 日均值",
    ]),
  );
  $("plan").innerHTML =
    "<b>预计支出 " +
    money(plan.spent) +
    "　剩余 " +
    money(plan.budget - plan.spent) +
    "</b>" +
    table(
      ["商品", "件数", "单价", "采购金额"],
      plan.lines.map((l) => [
        l.name,
        l.qty,
        money(l.cost / l.qty),
        money(l.cost),
      ]),
    );
  $("submit").disabled = !plan.lines.length;
  $("history").innerHTML =
    plans
      .map((p) => {
        const action = (key, label) =>
          '<button onclick="advance(' +
          p.id +
          ",'" +
          key +
          "')\">" +
          label +
          "</button>";
        return (
          '<div class="record"><div class="row"><b>#' +
          p.id +
          "　" +
          money(p.spent) +
          "</b><em>" +
          states[p.state] +
          "</em></div><p>" +
          p.lines.map((l) => l.name + " × " + l.qty).join("，") +
          "</p>" +
          (p.state === "pending"
            ? action("approved", "通过") + action("rejected", "驳回")
            : p.state === "approved"
              ? action("received", "模拟收货")
              : "") +
          "</div>"
        );
      })
      .join("") || "<p>暂无申请。核对预算和明细后发起第一笔。</p>";
}
async function refresh() {
  const seq = ++serial;
  const data = await post("board", options());
  if (seq !== serial) return;
  board = data;
  render();
  $("answer").textContent =
    "选择问题查看分析依据，或输入你想了解的经营问题。查询只读取当前全店数据。";
}
function explain(i) {
  const p = board.stock[i];
  $("modal").innerHTML =
    "<h2>" +
    p.name +
    " · " +
    p.sku +
    "</h2><p>最近四周滚动回测，实际销量 " +
    p.observed +
    " 件。下表统计每周绝对误差之和，取较小者。</p>" +
    table(
      ["方法", "误差 / 件"],
      [
        ["14 日均值", p.errors.mean14],
        ["上周同期", p.errors.weekday],
      ],
    ) +
    "<p>预测未来 " +
    (p.lead + 7) +
    " 天共售出 " +
    p.target +
    " 件。扣减 " +
    p.available +
    " 件现货与 " +
    p.inbound +
    " 件在途后，待补 " +
    p.gap +
    " 件。每批 " +
    p.batch +
    " 件。</p>";
  dialog.showModal();
}
async function mutate(path, data) {
  try {
    await post(path, data);
    if (dialog.open) dialog.close();
    notify("本地记录已更新");
  } catch (e) {
    if (dialog.open) dialog.close();
    notify(e.message);
  }
  await refresh();
}
function advance(id, action) {
  return mutate("plans/" + id, { action });
}
$("sale").onclick = () => {
  const token = crypto.randomUUID();
  $("modal").innerHTML =
    '<h2>模拟已付款订单</h2><p>按标价成交并立即扣减现货，重新计算指标和库存。</p><form id="order"><select id="sku">' +
    board.stock
      .map(
        (p) =>
          '<option value="' +
          p.sku +
          '">' +
          p.name +
          " · 余 " +
          p.available +
          "</option>",
      )
      .join("") +
    '</select><input id="qty" aria-label="数量" type="number" value="1" min="1" max="10000" required><button>确认成交</button></form>';
  $("order").onsubmit = (e) => {
    e.preventDefault();
    mutate("orders", { token, sku: $("sku").value, qty: +$("qty").value });
  };
  dialog.showModal();
};
$("submit").onclick = () => {
  const p = board.plan;
  if (+$("budget").value !== p.budget) return notify("请先重新计算");
  $("submit").disabled = true;
  mutate("plans", {
    token: crypto.randomUUID(),
    basis: p.basis,
    budget: p.budget,
  });
};
$("calc").onsubmit = (e) => {
  e.preventDefault();
  currentBudget = +$("budget").value;
  refresh();
};
$("days").onchange = refresh;
$("chat").onsubmit = async (e) => {
  e.preventDefault();
  const seq = serial;
  const send = $("chat").querySelector("button");
  if (send.disabled) return;
  send.disabled = true;
  $("answer").textContent = "查询中…";
  try {
    const a = await post("ask", {
      ...options(),
      question: $("question").value,
    });
    if (seq === serial) {
      $("answer").textContent =
        a.text +
        "\n" +
        a.source +
        " · " +
        (a.trace.join(" → ") || "未调用工具");
      $("question").value = "";
    }
  } finally {
    send.disabled = false;
  }
};
$("prompts").onclick = (e) => {
  if (e.target.tagName === "BUTTON") {
    $("question").value = e.target.textContent;
    $("chat").requestSubmit();
  }
};
window.addEventListener("unhandledrejection", (e) => notify(e.reason.message));
window.onhashchange = navigate;
navigate();
refresh();
