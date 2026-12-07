
var HEDEF = "bubblecizim";
var yapildi = false;
function duzenle(w) {
  if (yapildi || !w) return;
  var sinif = String(w.resourceClass || "").toLowerCase();
  if (sinif.indexOf(HEDEF) < 0) return;
  var a = null;
  try { a = workspace.clientArea(KWin.PlacementArea, w); } catch (e1) {}
  if (!a || !a.width) { try { a = workspace.clientArea(KWin.PlacementArea, workspace.activeScreen, workspace.currentDesktop); } catch (e2) {} }
  if (!a || !a.width) { var s = workspace.virtualScreenSize; a = {x: 0, y: 0, width: s.width, height: s.height}; }
  var gw = a.width * 0.7, gh = a.height * 0.72;
  var g = {x: a.x + (a.width - gw) / 2, y: a.y + (a.height - gh) / 2, width: gw, height: gh};
  if (w.frameGeometry !== undefined) { w.frameGeometry = g; } else { w.geometry = g; }
  if (workspace.activeWindow !== undefined) { workspace.activeWindow = w; } else { workspace.activeClient = w; }
  yapildi = true;
}
if (workspace.windowAdded) { workspace.windowAdded.connect(duzenle); } else { workspace.clientAdded.connect(duzenle); }
