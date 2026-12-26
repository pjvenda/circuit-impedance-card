// Development only. Home Assistant lets browsers cache /local files for 31 days,
// so load the card from a new address each time the page is opened.
import(`/local/dev/circuit-impedance-card.js?t=${Date.now()}`);
