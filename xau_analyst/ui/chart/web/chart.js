/* Chart page controller. Python drives it through window.App.* (runJavaScript)
 * and receives events through the Qt WebChannel object `bridge`.
 *
 * All `time` values here are DISPLAY time (UTC shifted to the user's display
 * zone, e.g. Thailand GMT+7) because Lightweight Charts formats times as UTC.
 * Python performs the shift and the reverse shift.
 */
(function () {
  'use strict';
  const LWC = window.LightweightCharts;
  const el = document.getElementById('chart');
  const legend = document.getElementById('legend');
  const banner = document.getElementById('banner');
  const hint = document.getElementById('toolhint');
  const emptyEl = document.getElementById('empty');

  const UP = '#26a69a', DOWN = '#ef5350';
  const state = {
    symbol: 'XAUUSD', tf: 'M5', tfSeconds: 300, digits: 2,
    bars: [], times: [], chartType: 'candles',
    tool: 'cursor', placing: null, drag: null,
    historyLoading: false, historyExhausted: false,
  };

  let bridge = null;
  function send(method, payload) {
    if (bridge && bridge[method]) bridge[method](typeof payload === 'string' ? payload : JSON.stringify(payload));
  }

  const chart = LWC.createChart(el, {
    autoSize: true,
    layout: { background: { type: 'solid', color: '#131722' }, textColor: '#b2b5be', fontSize: 11, attributionLogo: true },
    grid: { vertLines: { color: 'rgba(42,46,57,0.6)' }, horzLines: { color: 'rgba(42,46,57,0.6)' } },
    crosshair: { mode: LWC.CrosshairMode.Normal },
    rightPriceScale: { borderColor: '#2a2e39', scaleMargins: { top: 0.08, bottom: 0.2 } },
    timeScale: { borderColor: '#2a2e39', timeVisible: true, secondsVisible: false, rightOffset: 8, barSpacing: 7 },
    localization: { priceFormatter: (p) => p.toFixed(state.digits) },
  });

  let series = null;
  const volume = chart.addSeries(LWC.HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false });
  chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  let askLine = null;

  const layer = new window.DrawingLayer({
    chart: chart,
    series: () => series,
    times: () => state.times,
    tfSeconds: () => state.tfSeconds,
    digits: () => state.digits,
  });

  function makeSeries(type) {
    if (series) { series.detachPrimitive(layer); chart.removeSeries(series); askLine = null; }
    const pf = { type: 'price', precision: state.digits, minMove: Math.pow(10, -state.digits) };
    if (type === 'bars') series = chart.addSeries(LWC.BarSeries, { upColor: UP, downColor: DOWN, priceFormat: pf });
    else if (type === 'line') series = chart.addSeries(LWC.LineSeries, { color: '#2962ff', lineWidth: 2, priceFormat: pf });
    else if (type === 'area') series = chart.addSeries(LWC.AreaSeries, { lineColor: '#2962ff', topColor: 'rgba(41,98,255,0.35)', bottomColor: 'rgba(41,98,255,0.02)', priceFormat: pf });
    else series = chart.addSeries(LWC.CandlestickSeries, { upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, priceFormat: pf });
    series.attachPrimitive(layer);
    state.chartType = type;
  }

  function toSeriesData(bars) {
    if (state.chartType === 'line' || state.chartType === 'area') return bars.map((b) => ({ time: b.time, value: b.close }));
    return bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
  }
  function toVolume(bars) {
    return bars.map((b) => ({ time: b.time, value: b.tick_volume, color: b.close >= b.open ? 'rgba(38,166,154,0.35)' : 'rgba(239,83,80,0.35)' }));
  }

  // ---------- legend ----------
  function fmt(v) { return v === undefined || v === null ? '—' : Number(v).toFixed(state.digits); }
  function renderLegend(bar) {
    const b = bar || state.bars[state.bars.length - 1];
    if (!b) { legend.innerHTML = '<span class="sym">' + state.symbol + ' · ' + state.tf + '</span>'; return; }
    const cls = b.close >= b.open ? 'up' : 'dn';
    const chg = b.close - b.open;
    legend.innerHTML = '<span class="sym">' + state.symbol + ' · ' + state.tf + '</span>' +
      '<span class="k">O</span> <span class="' + cls + '">' + fmt(b.open) + '</span>' +
      '<span class="k">H</span> <span class="' + cls + '">' + fmt(b.high) + '</span>' +
      '<span class="k">L</span> <span class="' + cls + '">' + fmt(b.low) + '</span>' +
      '<span class="k">C</span> <span class="' + cls + '">' + fmt(b.close) + '</span>' +
      ' <span class="' + cls + '">' + (chg >= 0 ? '+' : '') + chg.toFixed(state.digits) + '</span>' +
      '<span class="k">Tick vol</span> ' + (b.tick_volume ?? '—');
  }
  chart.subscribeCrosshairMove((param) => {
    if (!param || param.time === undefined) { renderLegend(null); return; }
    const idx = findIndex(param.time);
    renderLegend(idx >= 0 ? state.bars[idx] : null);
  });
  function findIndex(t) {
    let lo = 0, hi = state.times.length - 1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (state.times[m] === t) return m; if (state.times[m] < t) lo = m + 1; else hi = m - 1; }
    return -1;
  }

  // ---------- history paging ----------
  chart.timeScale().subscribeVisibleLogicalRangeChange((r) => {
    if (!r || state.historyLoading || state.historyExhausted || !state.bars.length) return;
    if (r.from < 15) { state.historyLoading = true; send('requestHistory', String(state.times[0])); }
  });

  // ---------- drawing interaction ----------
  const TOOL_HINTS = {
    hline: 'Click to place a horizontal line', marker: 'Click to place a price marker', text: 'Click to place text',
    trendline: 'Click start point, then end point', rect: 'Click one corner, then the opposite corner', fib: 'Click swing start, then swing end',
  };
  function setScrollEnabled(on) { chart.applyOptions({ handleScroll: on, handleScale: on }); }
  function localXY(ev) { const r = el.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; }
  function paneWidth() { return chart.timeScale().width(); }
  function newId() { return 'd' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7); }
  function emitSave(d) { send('saveDrawing', { id: d.id, kind: d.kind, points: d.points, text: d.text || '', color: d.color || '' }); }

  el.addEventListener('mousedown', (ev) => {
    if (ev.button !== 0 || !series) return;
    const { x, y } = localXY(ev);
    if (x > paneWidth()) return; // on the price scale
    if (state.tool !== 'cursor') {
      ev.preventDefault(); ev.stopPropagation();
      const p = layer.fromXY(x, y);
      if (!p) return;
      if (!state.placing) {
        const d = { id: newId(), kind: state.tool, points: [p], text: '' };
        if (window.DrawingLayer.isTwoPoint(state.tool)) { d.points.push({ ...p }); state.placing = d; layer.preview = d; setScrollEnabled(false); }
        else {
          if (d.kind === 'text') { const t = window.prompt('Text', ''); if (!t) { App.setTool('cursor'); return; } d.text = t; }
          finishPlacement(d);
        }
      } else {
        state.placing.points[1] = p;
        finishPlacement(state.placing);
      }
      layer.update();
      return;
    }
    const hit = layer.hitTest(x, y, paneWidth());
    if (hit) {
      ev.preventDefault(); ev.stopPropagation();
      layer.selectedId = hit.drawing.id;
      state.drag = { d: hit.drawing, handle: hit.handle, start: layer.fromXY(x, y), orig: hit.drawing.points.map((p) => ({ ...p })), moved: false };
      setScrollEnabled(false);
      send('selectionChanged', hit.drawing.id);
    } else if (layer.selectedId) {
      layer.selectedId = null; send('selectionChanged', '');
    }
    layer.update();
  }, true);

  window.addEventListener('mousemove', (ev) => {
    if (!series) return;
    const { x, y } = localXY(ev);
    if (state.placing) { const p = layer.fromXY(x, y); if (p) { state.placing.points[1] = p; layer.update(); } return; }
    if (!state.drag) return;
    const cur = layer.fromXY(x, y);
    if (!cur || !state.drag.start) return;
    const dr = state.drag;
    dr.moved = true;
    if (dr.handle >= 0) {
      dr.d.points[dr.handle] = dr.d.kind === 'hline' ? { time: dr.orig[0].time, price: cur.price } : cur;
    } else {
      const dt = cur.time - dr.start.time, dp = cur.price - dr.start.price;
      dr.d.points = dr.orig.map((p) => ({ time: dr.d.kind === 'hline' ? p.time : Math.round(p.time + dt), price: p.price + dp }));
    }
    layer.update();
  }, true);

  window.addEventListener('mouseup', () => {
    if (state.drag) { if (state.drag.moved) emitSave(state.drag.d); state.drag = null; setScrollEnabled(true); }
  }, true);

  el.addEventListener('dblclick', (ev) => {
    const { x, y } = localXY(ev);
    const hit = layer.hitTest(x, y, paneWidth());
    if (hit && (hit.drawing.kind === 'text' || hit.drawing.kind === 'marker')) {
      const t = window.prompt(hit.drawing.kind === 'text' ? 'Text' : 'Marker label', hit.drawing.text || '');
      if (t !== null) { hit.drawing.text = t; emitSave(hit.drawing); layer.update(); }
    }
  });

  window.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') { if (state.placing) { state.placing = null; layer.preview = null; setScrollEnabled(true); } App.setTool('cursor'); layer.update(); }
    if ((ev.key === 'Delete' || ev.key === 'Backspace') && layer.selectedId) App.deleteSelected();
  });

  function finishPlacement(d) {
    state.placing = null; layer.preview = null; setScrollEnabled(true);
    layer.drawings.push(d); layer.selectedId = d.id;
    emitSave(d);
    App.setTool('cursor');
  }

  // ---------- public API for Python ----------
  const App = {
    setData(payload) {
      const p = typeof payload === 'string' ? JSON.parse(payload) : payload;
      const symbolChanged = p.symbol !== state.symbol || p.tf !== state.tf || !series;
      state.symbol = p.symbol; state.tf = p.tf; state.tfSeconds = p.tfSeconds; state.digits = p.digits ?? state.digits;
      state.bars = p.bars; state.times = p.bars.map((b) => b.time);
      state.historyLoading = false; state.historyExhausted = false;
      if (!series || symbolChanged) makeSeries(state.chartType);
      series.applyOptions({ priceFormat: { type: 'price', precision: state.digits, minMove: Math.pow(10, -state.digits) } });
      series.setData(toSeriesData(state.bars));
      volume.setData(p.showVolume === false ? [] : toVolume(state.bars));
      emptyEl.style.display = state.bars.length ? 'none' : 'flex';
      if (!state.bars.length) emptyEl.textContent = p.emptyMessage || 'No data';
      if (symbolChanged) { chart.timeScale().resetTimeScale(); chart.timeScale().scrollToRealTime(); }
      renderLegend(null); layer.update();
    },
    prependHistory(payload) {
      const p = typeof payload === 'string' ? JSON.parse(payload) : payload;
      state.historyLoading = false;
      const older = p.bars.filter((b) => !state.times.length || b.time < state.times[0]);
      if (!older.length) { state.historyExhausted = true; return; }
      const range = chart.timeScale().getVisibleLogicalRange();
      state.bars = older.concat(state.bars); state.times = state.bars.map((b) => b.time);
      series.setData(toSeriesData(state.bars));
      volume.setData(toVolume(state.bars));
      if (range) chart.timeScale().setVisibleLogicalRange({ from: range.from + older.length, to: range.to + older.length });
      layer.update();
    },
    updateBar(payload) {
      const b = typeof payload === 'string' ? JSON.parse(payload) : payload;
      if (!series || !state.bars.length) return;
      const last = state.bars[state.bars.length - 1];
      if (b.time < last.time) return;
      if (b.time === last.time) state.bars[state.bars.length - 1] = b; else { state.bars.push(b); state.times.push(b.time); }
      series.update(toSeriesData([b])[0]);
      volume.update(toVolume([b])[0]);
      renderLegend(null);
    },
    setQuote(payload) {
      const q = typeof payload === 'string' ? JSON.parse(payload) : payload;
      if (!series) return;
      if (q.ask === null || q.ask === undefined) { if (askLine) { series.removePriceLine(askLine); askLine = null; } return; }
      const opts = { price: q.ask, color: '#ef5350', lineWidth: 1, lineStyle: LWC.LineStyle.Dotted, axisLabelVisible: true, title: 'Ask' };
      if (askLine) askLine.applyOptions(opts); else askLine = series.createPriceLine(opts);
    },
    setChartType(type) {
      makeSeries(type);
      series.setData(toSeriesData(state.bars));
      layer.update();
    },
    setDrawings(payload) {
      layer.drawings = typeof payload === 'string' ? JSON.parse(payload) : payload;
      layer.selectedId = null; layer.update();
    },
    setTool(tool) {
      if (state.placing) { state.placing = null; layer.preview = null; setScrollEnabled(true); }
      state.tool = tool;
      el.style.cursor = tool === 'cursor' ? 'default' : 'crosshair';
      hint.style.display = TOOL_HINTS[tool] ? 'block' : 'none';
      hint.textContent = TOOL_HINTS[tool] || '';
      send('toolChanged', tool);
    },
    deleteSelected() {
      const id = layer.selectedId;
      if (!id) return;
      layer.drawings = layer.drawings.filter((d) => d.id !== id);
      layer.selectedId = null; layer.update();
      send('deleteDrawing', id);
      send('selectionChanged', '');
    },
    clearDrawings() {
      const ids = layer.drawings.map((d) => d.id);
      layer.drawings = []; layer.selectedId = null; layer.update();
      ids.forEach((id) => send('deleteDrawing', id));
    },
    scrollToLatest() { chart.timeScale().scrollToRealTime(); },
    resetZoom() { chart.timeScale().resetTimeScale(); chart.priceScale('right').applyOptions({ autoScale: true }); },
    setBanner(kind, text) { banner.className = kind || ''; banner.textContent = text || ''; },
    debugState() { return JSON.stringify({ bars: state.bars.length, tool: state.tool, drawings: layer.drawings.length, chartType: state.chartType }); },
  };
  window.App = App;
  makeSeries('candles');

  if (window.qt && window.qt.webChannelTransport) {
    new QWebChannel(window.qt.webChannelTransport, (channel) => { bridge = channel.objects.bridge; send('ready', ''); });
  }
  window.addEventListener('error', (e) => send('jsError', String(e.message) + ' @' + e.lineno));
})();
