// The review build embeds a fixed set of checked responses from the demo container.
const review = JSON.parse(byId("review-data").textContent);
const bakery = "SUP-0002";

async function read(path, query = {}) {
  if (path === "/catalog") return { products: review.products };
  const day = review.days[query.asOf];
  if (!day || (query.warehouse && query.warehouse !== site)) throw new Error("Unknown review scope.");
  if (path === "/weather" && query.source === "replay") return day.weather;
  if (path === "/suppliers/performance") return { suppliers: day.suppliers };
  if (path === "/suppliers/outstanding") return { orders: day.orders[query.supplier] };
  if (path === "/suppliers/lead-times") return { leadTimes: day.history[query.supplier] };
  if (path.startsWith("/inventory/next-lot/")) return day.lots[decodeURIComponent(path.split("/").pop())];
  throw new Error("Unavailable in the review.");
}

function showBrief() {
  const day = byId("as-of").value;
  const selection = review.days[day];
  const known = day === "2026-12-11";
  const first = selection.orders[bakery]?.[0];
  const button = byId("inspect-bakery");
  button.disabled = !first;
  const label = known ? "Supplier call" : "Planning scenario";
  const detail = known && first
    ? "Golden Oven is short " + numbers.format(first.lines[0].short) + " gingerbread house kits due " + dayLabel(first.dueDate) + ". Review the order before calling."
    : "These figures use the orders and receipts in the 11 December snapshot. Future deliveries are unknown.";
  byId("handover").replaceChildren(element("strong", label), element("span", detail));
}

byId("inspect-bakery").addEventListener("click", () => {
  const action = byId("outstanding-" + bakery);
  if (!action) return;
  if (state.activeSupplier !== bakery) action.click();
  else {
    byId("outstanding-panel").scrollIntoView({block:"start"});
    byId("outstanding-heading").focus({preventScroll:true});
  }
});
function labelReview() {
  byId("date-note").textContent = "Saved SCO data · No live updates";
}
byId("as-of").addEventListener("change", showBrief);
document.addEventListener("DOMContentLoaded", () => byId("as-of").addEventListener("change", labelReview), { once: true });
showBrief();
labelReview();
