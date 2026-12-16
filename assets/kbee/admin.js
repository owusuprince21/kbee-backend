/* Kbee admin: sidebar groups behave as an accordion (one group open at a time). */
document.addEventListener("click", function (event) {
  var link = event.target.closest("#navigation > .nav-item > .nav-link");
  if (!link) return;
  var item = link.parentElement;
  if (!item.querySelector(":scope > .nav-treeview")) return;
  document.querySelectorAll("#navigation > .nav-item.menu-open").forEach(function (other) {
    if (other !== item) {
      var toggle = other.querySelector(":scope > .nav-link");
      if (toggle) toggle.click();  // let AdminLTE animate the close
    }
  });
}, true);
