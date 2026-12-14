function lineTotal(item) {
  return item.price * item.quantity;
}

function subtotal(items) {
  return items.reduce((sum, item) => sum + lineTotal(item), 0);
}
