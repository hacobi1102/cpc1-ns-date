/* KDCPC1 UI Kit — Standalone Offline Accessible UI Helpers v1.2
 * Zero external dependencies | Works with or without Tailwind CSS
 */
(() => {
  const EYE_SHOW_SVG =
    '<svg class="ds-icon-sm w-4 h-4" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/>' +
    '<circle cx="12" cy="12" r="3"/></svg>';
  const EYE_HIDE_SVG =
    '<svg class="ds-icon-sm w-4 h-4" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M10.7 5.1A10.6 10.6 0 0 1 12 5c6.5 0 10 7 10 7a18.4 18.4 0 0 1-3.3 4.3"/>' +
    '<path d="M6.6 6.6A18.3 18.3 0 0 0 2 12s3.5 7 10 7a10.4 10.4 0 0 0 5.4-1.6"/>' +
    '<line x1="2" y1="2" x2="22" y2="22"/></svg>';

  function initPasswordToggles(root = document) {
    root.querySelectorAll("[data-pw-toggle]").forEach((btn) => {
      if (btn.dataset.pwBound === "1") return;
      const targetId = btn.getAttribute("data-pw-toggle");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      btn.dataset.pwBound = "1";
      const sync = (visible) => {
        input.type = visible ? "text" : "password";
        btn.setAttribute("aria-pressed", visible ? "true" : "false");
        btn.setAttribute("aria-label", visible ? "Ẩn mật khẩu" : "Hiện mật khẩu");
        btn.innerHTML = visible ? EYE_HIDE_SVG : EYE_SHOW_SVG;
      };
      sync(input.type === "text");
      btn.closest("dialog")?.addEventListener("close", () => sync(false));
      btn.addEventListener("click", () => sync(input.type === "password"));
    });
  }

  function initUserMenu() {
    const btn = document.getElementById("user-menu-btn");
    const panel = document.getElementById("user-menu-panel");
    if (!btn || !panel || btn.dataset.menuBound === "1") return;
    btn.dataset.menuBound = "1";

    const setOpen = (open, restoreFocus = false) => {
      panel.classList.toggle("hidden", !open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open && restoreFocus) btn.focus();
    };

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setOpen(panel.classList.contains("hidden"));
    });

    document.addEventListener("click", (e) => {
      if (!panel.classList.contains("hidden") && !panel.contains(e.target) && !btn.contains(e.target)) {
        setOpen(false);
      }
    });

    document.addEventListener("focusin", (e) => {
      if (!panel.classList.contains("hidden") && !panel.contains(e.target) && !btn.contains(e.target)) {
        setOpen(false);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !panel.classList.contains("hidden")) {
        e.preventDefault();
        setOpen(false, true);
      }
    });
  }

  function initTabs(root = document) {
    root.querySelectorAll('[role="tablist"][data-ds-tabs]').forEach((tablist) => {
      if (tablist.dataset.tabsBound === "1") return;
      tablist.dataset.tabsBound = "1";
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      if (!tabs.length) return;

      const activate = (nextTab, moveFocus = false) => {
        tabs.forEach((tab) => {
          const active = tab === nextTab;
          tab.setAttribute("aria-selected", active ? "true" : "false");
          tab.tabIndex = active ? 0 : -1;
          const panelId = tab.getAttribute("aria-controls");
          const panel = panelId ? document.getElementById(panelId) : null;
          if (panel) panel.classList.toggle("hidden", !active);
        });
        if (moveFocus) nextTab.focus();
      };

      const initial = tabs.find((t) => t.getAttribute("aria-selected") === "true") || tabs[0];
      activate(initial, false);

      tabs.forEach((tab, idx) => {
        tab.addEventListener("click", () => activate(tab, false));
        tab.addEventListener("keydown", (e) => {
          let targetIdx = null;
          if (e.key === "ArrowRight") targetIdx = (idx + 1) % tabs.length;
          else if (e.key === "ArrowLeft") targetIdx = (idx - 1 + tabs.length) % tabs.length;
          else if (e.key === "Home") targetIdx = 0;
          else if (e.key === "End") targetIdx = tabs.length - 1;
          if (targetIdx !== null) {
            e.preventDefault();
            activate(tabs[targetIdx], true);
          }
        });
      });
    });
  }

  function openModal(dlg, focusTarget) {
    if (!dlg) return;
    dlg._prevFocus = document.activeElement;
    if (typeof dlg.showModal === "function") {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute("open", "");
    }
    if (focusTarget && typeof focusTarget.focus === "function") {
      focusTarget.focus();
    }
  }

  function closeModal(dlg) {
    if (!dlg) return;
    if (typeof dlg.close === "function") {
      if (dlg.open) dlg.close();
    } else {
      dlg.removeAttribute("open");
    }
    if (dlg._prevFocus && typeof dlg._prevFocus.focus === "function") {
      dlg._prevFocus.focus();
    }
  }

  function initDialogTriggers(root = document) {
    root.querySelectorAll("[data-dialog-open]").forEach((btn) => {
      if (btn.dataset.dlgOpenBound === "1") return;
      btn.dataset.dlgOpenBound = "1";
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-dialog-open");
        const dlg = id ? document.getElementById(id) : null;
        if (!dlg) return;
        const firstInput = dlg.querySelector("input:not([type='hidden']):not([disabled]), select:not([disabled]), textarea:not([disabled])");
        openModal(dlg, firstInput);
      });
    });

    root.querySelectorAll("[data-dialog-close]").forEach((btn) => {
      if (btn.dataset.dlgCloseBound === "1") return;
      btn.dataset.dlgCloseBound = "1";
      btn.addEventListener("click", () => {
        const explicitId = btn.getAttribute("data-dialog-close");
        const dlg = explicitId ? document.getElementById(explicitId) : btn.closest("dialog");
        closeModal(dlg);
      });
    });
  }

  function setStatus(el, type, message) {
    if (!el) return;
    const toneMap = {
      success: "ds-alert ds-alert-success",
      danger: "ds-alert ds-alert-danger",
      warning: "ds-alert ds-alert-warning",
      info: "ds-alert ds-alert-info",
    };
    el.className = toneMap[type] || toneMap.info;
    el.setAttribute("role", type === "danger" ? "alert" : "status");
    el.setAttribute("aria-live", type === "danger" ? "assertive" : "polite");
    el.textContent = message;
  }

  // Content outside a native modal is inert, including any page-level toast.
  function setDialogError(dlg, message) {
    const box = dlg?.querySelector("[data-dialog-error]");
    if (!box) return;
    box.hidden = !message;
    box.textContent = message || "";
    if (message && dlg.open) box.focus();
  }

  function startCooldown(btn, seconds, idleLabel) {
    if (!btn) return;
    let remaining = seconds;
    btn.disabled = true;
    const update = () => {
      if (remaining <= 0) {
        btn.disabled = false;
        btn.textContent = idleLabel;
        return;
      }
      btn.textContent = `Gửi lại (${remaining}s)`;
      remaining -= 1;
      window.setTimeout(update, 1000);
    };
    update();
  }

  function wirePasswordConfirm(pwInput, confirmInput, errorEl) {
    if (!pwInput || !confirmInput || !errorEl) return;
    const check = () => {
      const p1 = pwInput.value;
      const p2 = confirmInput.value;
      if (!p2) {
        confirmInput.removeAttribute("aria-invalid");
        errorEl.textContent = "";
        errorEl.classList.add("hidden");
        return true;
      }
      if (p1 !== p2) {
        confirmInput.setAttribute("aria-invalid", "true");
        errorEl.textContent = "Mật khẩu xác nhận không khớp với mật khẩu mới.";
        errorEl.classList.remove("hidden");
        return false;
      }
      confirmInput.removeAttribute("aria-invalid");
      errorEl.textContent = "";
      errorEl.classList.add("hidden");
      return true;
    };
    pwInput.addEventListener("input", check);
    confirmInput.addEventListener("input", check);
    confirmInput.addEventListener("blur", check);
    const form = confirmInput.form;
    if (form) {
      form.addEventListener("submit", (e) => {
        if (!check()) {
          e.preventDefault();
          confirmInput.focus();
        }
      });
    }
  }

  function confirmDialog({
    title = "Xác nhận thao tác",
    message = "Bạn có chắc chắn muốn tiếp tục?",
    confirmLabel = "Xác nhận",
    cancelLabel = "Hủy bỏ",
    tone = "danger",
  }) {
    return new Promise((resolve) => {
      let dlg = document.getElementById("kd-confirm-dialog");
      if (!dlg) {
        dlg = document.createElement("dialog");
        dlg.id = "kd-confirm-dialog";
        dlg.className = "ds-dialog";
        dlg.setAttribute("role", "alertdialog");
        dlg.setAttribute("aria-modal", "true");
        dlg.setAttribute("aria-labelledby", "kd-dlg-title");
        dlg.setAttribute("aria-describedby", "kd-dlg-msg");
        dlg.innerHTML =
          '<div class="ds-dialog-header">' +
            '<h2 id="kd-dlg-title" class="ds-dialog-title"></h2>' +
          '</div>' +
          '<div class="ds-dialog-body">' +
            '<p id="kd-dlg-msg" class="ds-dialog-msg"></p>' +
          '</div>' +
          '<div class="ds-dialog-footer">' +
            '<button type="button" id="kd-dlg-cancel" class="ds-btn ds-btn-secondary"></button>' +
            '<button type="button" id="kd-dlg-ok" class="ds-btn"></button>' +
          '</div>';
        document.body.appendChild(dlg);
      }

      const prevFocus = document.activeElement;
      const titleEl = dlg.querySelector("#kd-dlg-title");
      const msgEl = dlg.querySelector("#kd-dlg-msg");
      const cancelBtn = dlg.querySelector("#kd-dlg-cancel");
      const okBtn = dlg.querySelector("#kd-dlg-ok");

      titleEl.textContent = title;
      msgEl.textContent = message;
      cancelBtn.textContent = cancelLabel;
      okBtn.textContent = confirmLabel;
      okBtn.className = "ds-btn " + (tone === "primary" ? "ds-btn-primary" : "ds-btn-danger");

      let settled = false;
      const finish = (val) => {
        if (settled) return;
        settled = true;
        if (dlg.open) dlg.close();
        cancelBtn.removeEventListener("click", onCancel);
        okBtn.removeEventListener("click", onOk);
        dlg.removeEventListener("cancel", onCancel);
        if (prevFocus && typeof prevFocus.focus === "function") prevFocus.focus();
        resolve(val);
      };
      const onCancel = (e) => {
        if (e && e.type === "cancel") e.preventDefault();
        finish(false);
      };
      const onOk = () => finish(true);

      cancelBtn.addEventListener("click", onCancel);
      okBtn.addEventListener("click", onOk);
      dlg.addEventListener("cancel", onCancel);

      if (typeof dlg.showModal === "function") {
        dlg.showModal();
        cancelBtn.focus();
      } else {
        finish(window.confirm(message));
      }
    });
  }

  function initOtpInputs(root = document) {
    root.querySelectorAll('input[autocomplete="one-time-code"]').forEach((inp) => {
      if (inp.dataset.otpBound === "1") return;
      inp.dataset.otpBound = "1";
      inp.addEventListener("paste", (e) => {
        const text = (e.clipboardData || window.clipboardData)?.getData("text") || "";
        const digits = text.replace(/\D+/g, "").slice(0, 6);
        if (digits) {
          e.preventDefault();
          inp.value = digits;
          inp.dispatchEvent(new Event("input", { bubbles: true }));
        }
      });
      inp.addEventListener("input", () => {
        const clean = (inp.value || "").replace(/\D+/g, "").slice(0, 6);
        if (inp.value !== clean) inp.value = clean;
      });
    });
  }

  window.KDUI = {
    initPasswordToggles,
    initOtpInputs,
    initUserMenu,
    initTabs,
    initDialogTriggers,
    openModal,
    closeModal,
    setStatus,
    setDialogError,
    startCooldown,
    wirePasswordConfirm,
    confirmDialog,
  };

  const boot = () => {
    initPasswordToggles();
    initOtpInputs();
    initUserMenu();
    document.addEventListener("close", (e) => {
      if (e.target instanceof Element && e.target.matches("dialog")) setDialogError(e.target, "");
    }, true);
    initTabs();
    initDialogTriggers();
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
