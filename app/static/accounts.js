/* 入口後台「帳號管理」清單（v5.7.0）：角色下拉選單、系統管理員與平台管理員勾選，按「套用變更」一次送出。
   - 變更的格子標示、即時計數「已變更 N 項」，有未套用的變更時離開頁面先提醒。
   - 角色改成不能擔任系統管理員的角色時，自動取消並停用「系統管理員」（伺服器也同樣檢查）。
   - 按「套用變更」先開確認視窗列出每一項變更；有平台管理員或系統管理員的變更時要輸入密碼，
     會移除專案最後一位系統管理員時要勾選確認（人數由伺服器提供，含篩選掉的帳號）。
   - 套用失敗回到清單時放回剛才的選擇（sessionStorage，只放回原始值沒有變的格子）。
   - 送出時只送有變的格子（沒變的格子連同原始值停用、不送出），帳號很多時表單也不會太大。
   沒有腳本時表單照常送出全部欄位，由伺服器比對差異（密碼與確認欄位在 noscript 中）。 */
(function () {
  "use strict";
  var form = document.querySelector("form[data-accounts-form]");
  if (!form) return;
  var KEY = "accounts-pending";
  var dlg = form.querySelector("[data-apply-dlg]");
  var okBtn = form.querySelector("[data-dlg-ok]");
  var countEl = form.querySelector("[data-apply-count]");
  var submitBtn = form.querySelector("[data-apply-submit]");
  var revertBtn = form.querySelector("[data-apply-revert]");
  var bar = form.querySelector("[data-apply-bar]");
  var submitting = false;
  var projects = {};
  form.querySelectorAll("th[data-code]").forEach(function (th) {
    projects[th.dataset.code] = {name: th.dataset.name, total: parseInt(th.dataset.saTotal, 10) || 0,
                                 portal: th.dataset.portal === "1"};
  });

  function controls() {
    return Array.prototype.filter.call(form.querySelectorAll("select[data-orig], input[type=checkbox][data-orig]"),
                                       function (el) { return !el.closest("dialog"); });
  }
  function value(el) { return el.type === "checkbox" ? (el.checked ? "1" : "0") : el.value; }
  function saOf(sel) { return form.querySelector('input[name="' + sel.name.replace(/^role-/, "sa-") + '"]'); }
  function eligible(sel) { return (sel.dataset.eligible || "").split(" ").indexOf(sel.value) >= 0; }
  function syncSa(sel) {
    var sa = saOf(sel);
    if (!sa) return;
    if (eligible(sel)) {
      if (sa.disabled) { sa.disabled = false; if (sel.value === sel.dataset.orig) sa.checked = sa.dataset.orig === "1"; }
    } else {
      sa.checked = false;
      sa.disabled = true;
    }
  }
  function roleLabel(sel, v) {
    for (var i = 0; i < sel.options.length; i++) if (sel.options[i].value === v) return sel.options[i].textContent.trim();
    return v || "無權限";
  }
  function changes() {
    var out = [];
    controls().forEach(function (el) {
      // 沒有原始值的勾選（自己的個別指定：不能取消）不送出、不算變更
      if (el.type === "checkbox" && !form.querySelector('input[type=hidden][name="orig_' + el.name + '"]')) return;
      if (value(el) === el.dataset.orig) return;
      var tr = el.closest("tr");
      var who = tr ? tr.dataset.name || "" : "";
      var m = /^(role|sa)-\d+-(\w+)$/.exec(el.name);
      var p = m ? projects[m[2]] || {name: m[2]} : null;
      var c = {el: el, admin: el.type === "checkbox", code: m ? m[2] : "", remove: el.type === "checkbox" && !el.checked};
      if (m && m[1] === "role") {
        c.text = who + "：" + p.name + " 角色 " + roleLabel(el, el.dataset.orig) + " → " + roleLabel(el, el.value);
      } else if (m) {
        c.text = who + "：" + (el.checked ? "設為 " : "取消 ") + p.name + " 系統管理員";
        c.sa = true;
      } else {
        // 勾選框只代表個別指定；AD 群組的成員取消個別指定後仍是平台管理員
        c.text = who + "：" + (el.checked ? "設為平台管理員（個別指定）"
          : "取消平台管理員（個別指定）" + (el.dataset.group === "1" ? "，仍因 AD 群組是平台管理員" : ""));
      }
      out.push(c);
    });
    return out;
  }
  function refresh() {
    var list = changes();
    form.querySelectorAll("td.changed").forEach(function (td) { td.classList.remove("changed"); });
    list.forEach(function (c) { var td = c.el.closest("td"); if (td) td.classList.add("changed"); });
    var n = list.length;
    countEl.textContent = n ? "已變更 " + n + " 項，尚未套用" : "沒有變更";
    bar.classList.toggle("dirty", n > 0);
    submitBtn.disabled = n === 0;
    revertBtn.disabled = n === 0;
    return list;
  }

  form.addEventListener("change", function (e) {
    var t = e.target;
    if (t.closest && t.closest("dialog")) return;
    if (t.tagName === "SELECT" && t.dataset.orig !== undefined) syncSa(t);
    refresh();
  });
  form.addEventListener("reset", function () {
    setTimeout(function () {
      form.querySelectorAll("select[data-orig]").forEach(function (sel) {
        var sa = saOf(sel);
        if (sa && sa.dataset.orig !== undefined && form.querySelector('input[name="orig_' + sa.name + '"]')) {
          sa.disabled = !eligible(sel);
        }
      });
      refresh();
    }, 0);
  });

  // ---------- 確認視窗 ----------
  function setField(el, on) { el.disabled = !on; el.required = on; }
  function openDialog(list) {
    var ul = dlg.querySelector("[data-dlg-list]");
    ul.textContent = "";
    list.forEach(function (c) {
      var li = document.createElement("li");
      li.textContent = c.text;
      if (c.admin) li.className = "admin";
      ul.appendChild(li);
    });
    dlg.querySelector("[data-dlg-count]").textContent = String(list.length);
    // 最後一位系統管理員：這次套用後專案沒有實際生效的系統管理員（只算入口登入的專案，與伺服器相同）
    var delta = {}, removed = {};
    list.forEach(function (c) {
      if (!c.sa) return;
      delta[c.code] = (delta[c.code] || 0) + (c.remove ? -1 : 1);
      if (c.remove) removed[c.code] = true;
    });
    dlg.querySelectorAll("[data-dlg-nosa]").forEach(function (lab) {
      var code = lab.dataset.dlgNosa, p = projects[code] || {};
      var need = !!removed[code] && p.portal && p.total + (delta[code] || 0) <= 0;
      lab.hidden = !need;
      var box = lab.querySelector("input");
      setField(box, need);
      if (!need) box.checked = false;
    });
    var admin = list.some(function (c) { return c.admin; });
    var auth = dlg.querySelector("[data-dlg-auth]");
    auth.hidden = !admin;
    auth.querySelectorAll("input").forEach(function (i) { setField(i, admin); if (!admin) i.value = ""; });
    okBtn.textContent = admin ? "確認身分並套用" : "確認套用";
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
    var first = admin ? auth.querySelector("input[name=auth_username]") : okBtn;
    if (first) first.focus();
  }
  form.querySelector("[data-dlg-cancel]").addEventListener("click", function () { dlg.close(); });
  // 關閉視窗（取消、Esc）：視窗內的欄位停用，否則關著的必填欄位會擋住下一次送出
  dlg.addEventListener("close", function () {
    if (submitting) return;
    dlg.querySelectorAll("input").forEach(function (i) { setField(i, false); });
  });

  // 只送有變的格子：同一個帳號在同一個專案的角色與系統管理員一起送（伺服器成對比對），沒變的格子連同原始值停用
  function cellKey(name) {
    var m = /^(?:orig_)?(?:role|sa)-(\d+-\w+)$/.exec(name);
    if (m) return m[1];
    m = /^(?:orig_)?pa-(\d+)$/.exec(name);
    return m ? "pa-" + m[1] : "";
  }
  function trimUnchanged(list) {
    var keep = {};
    list.forEach(function (c) { keep[cellKey(c.el.name)] = true; });
    form.querySelectorAll("input[type=hidden][name^=orig_], select[data-orig], input[type=checkbox][data-orig]").forEach(function (el) {
      var k = cellKey(el.name);
      if (!k || keep[k] || el.disabled || el.closest("dialog")) return;
      el.disabled = true;
      el.dataset.trimmed = "1";
    });
  }
  function untrim() {
    form.querySelectorAll("[data-trimmed]").forEach(function (el) { el.disabled = false; delete el.dataset.trimmed; });
  }

  function savePending(list) {
    try {
      sessionStorage.setItem(KEY, JSON.stringify(list.map(function (c) {
        return {n: c.el.name, v: value(c.el), o: c.el.dataset.orig};
      })));
    } catch (e) { /* 私密瀏覽等：不放回 */ }
  }
  form.addEventListener("submit", function (e) {
    if (dlg.open && e.submitter === okBtn) {
      submitting = true;
      var list = changes();
      savePending(list);
      trimUnchanged(list);
      return;
    }
    e.preventDefault();
    var list = refresh();
    if (list.length) openDialog(list);
  });

  // ---------- 套用失敗：放回剛才的選擇 ----------
  function restore() {
    var saved = null;
    try {
      if (form.dataset.restore === "1") saved = JSON.parse(sessionStorage.getItem(KEY) || "null");
      sessionStorage.removeItem(KEY);
    } catch (e) { saved = null; }
    if (!Array.isArray(saved)) return;
    // 先放角色（會改變系統管理員能不能勾選），再放勾選
    saved.sort(function (a, b) { return (a.n.indexOf("role-") === 0 ? 0 : 1) - (b.n.indexOf("role-") === 0 ? 0 : 1); });
    saved.forEach(function (s) {
      var el = form.querySelector('[name="' + String(s.n).replace(/[^\w-]/g, "") + '"][data-orig]');
      if (!el || el.dataset.orig !== s.o) return;  // 資料已經變了：用新的資料
      if (el.type === "checkbox") { if (!el.disabled) el.checked = s.v === "1"; }
      else { el.value = s.v; syncSa(el); }
    });
  }
  restore();
  bar.classList.add("ready");  // 手機版：沒有變更時只顯示一行（沒有腳本時按鈕一直顯示）
  refresh();

  window.addEventListener("beforeunload", function (e) {
    if (!submitting && changes().length) { e.preventDefault(); e.returnValue = ""; }
  });
  window.addEventListener("pageshow", function (e) { if (e.persisted) { submitting = false; untrim(); refresh(); } });
})();
