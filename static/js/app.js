document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggleBtn = document.getElementById("sidebar-toggle");
  const closeBtn = document.getElementById("sidebar-close");

  const openSidebar = () => {
    if (!sidebar) return;
    sidebar.classList.remove("-translate-x-full");
    if (backdrop) backdrop.classList.remove("hidden");
  };

  const closeSidebar = () => {
    if (!sidebar) return;
    sidebar.classList.add("-translate-x-full");
    if (backdrop) backdrop.classList.add("hidden");
  };

  if (toggleBtn) toggleBtn.addEventListener("click", openSidebar);
  if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
  if (backdrop) backdrop.addEventListener("click", closeSidebar);

  const dialog = document.getElementById("confirm-delete-dialog");
  const deleteForm = document.getElementById("confirm-delete-form");
  const deleteMessage = document.getElementById("confirm-delete-message");
  const cancelBtn = document.getElementById("confirm-delete-cancel");

  if (cancelBtn && dialog) {
    cancelBtn.addEventListener("click", () => dialog.close());
  }

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-confirm-delete]");
    if (!trigger || !dialog || !deleteForm) return;
    event.preventDefault();
    deleteForm.action = trigger.getAttribute("data-delete-url") || "";
    const msg = trigger.getAttribute("data-delete-message");
    if (deleteMessage && msg) {
      deleteMessage.textContent = msg;
    }
    dialog.showModal();
  });
});

document.addEventListener("htmx:afterSwap", () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }
});
