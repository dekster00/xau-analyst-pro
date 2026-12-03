/* Drawing tools rendered as a Lightweight Charts series primitive.
 *
 * Drawings are stored as {id, kind, points:[{time, price}], text, color}, where
 * `time` is chart (display) time in seconds. Coordinates are mapped through a
 * bar-index interpolation so points can sit between bars, across weekend gaps
 * and beyond the last bar.
 *
 * Kinds: hline, trendline, rect, fib, text, marker
 */
(function () {
  'use strict';

  const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.705, 0.786, 1];
  const TWO_POINT = new Set(['trendline', 'rect', 'fib']);
  const DEFAULT_COLORS = {
    hline: '#2962ff', trendline: '#2962ff', rect: '#9c27b0', fib: '#f0b90b', text: '#d1d4dc', marker: '#00bcd4',
  };
  const HIT_PX = 6;

  class DrawingLayer {
    constructor(host) {
      this.host = host;            // {chart, series(), times(), tfSeconds(), digits()}
      this.drawings = [];
      this.selectedId = null;
      this.preview = null;         // drawing being placed
      this._requestUpdate = null;
      const self = this;
      this._paneView = {
        zOrder() { return 'top'; },
        renderer() { return { draw(target) { target.useMediaCoordinateSpace((scope) => self._draw(scope.context, scope.mediaSize)); } }; },
      };
    }

    // --- ISeriesPrimitive ---
    attached(p) { this._requestUpdate = p.requestUpdate; }
    detached() { this._requestUpdate = null; }
    updateAllViews() {}
    paneViews() { return [this._paneView]; }
    update() { if (this._requestUpdate) this._requestUpdate(); }

    // --- coordinate mapping ---
    timeToLogical(t) {
      const times = this.host.times();
      const n = times.length;
      const tf = this.host.tfSeconds();
      if (!n) return null;
      if (t <= times[0]) return (t - times[0]) / tf;
      if (t >= times[n - 1]) return (n - 1) + (t - times[n - 1]) / tf;
      let lo = 0, hi = n - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (times[mid] <= t) lo = mid; else hi = mid; }
      return lo + (t - times[lo]) / (times[hi] - times[lo]);
    }
    logicalToTime(l) {
      const times = this.host.times();
      const n = times.length;
      const tf = this.host.tfSeconds();
      if (!n) return null;
      if (l <= 0) return Math.round(times[0] + l * tf);
      if (l >= n - 1) return Math.round(times[n - 1] + (l - (n - 1)) * tf);
      const i = Math.floor(l);
      return Math.round(times[i] + (l - i) * (times[i + 1] - times[i]));
    }
    toXY(p) {
      const l = this.timeToLogical(p.time);
      const x = l === null ? null : this.host.chart.timeScale().logicalToCoordinate(l);
      const y = this.host.series().priceToCoordinate(p.price);
      return (x === null || y === null) ? null : { x, y };
    }
    fromXY(x, y) {
      const l = this.host.chart.timeScale().coordinateToLogical(x);
      const price = this.host.series().coordinateToPrice(y);
      if (l === null || price === null) return null;
      return { time: this.logicalToTime(l), price: Number(price.toFixed(this.host.digits())) };
    }

    // --- rendering ---
    _fmt(p) { return p.toFixed(this.host.digits()); }

    _draw(ctx, size) {
      const all = this.preview ? this.drawings.concat([this.preview]) : this.drawings;
      for (const d of all) {
        try { this._drawOne(ctx, size, d, d.id === this.selectedId || d === this.preview); }
        catch (e) { /* one bad drawing must not break the others */ }
      }
    }

    _drawOne(ctx, size, d, selected) {
      const color = d.color || DEFAULT_COLORS[d.kind];
      const pts = d.points.map((p) => this.toXY(p));
      if (pts.some((p) => p === null)) return;
      ctx.save();
      ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = selected ? 2 : 1.25;
      ctx.font = '11px -apple-system, "Segoe UI", Roboto, Arial, sans-serif';
      const [a, b] = pts;
      switch (d.kind) {
        case 'hline': {
          ctx.beginPath(); ctx.moveTo(0, a.y); ctx.lineTo(size.width, a.y); ctx.stroke();
          this._label(ctx, this._fmt(d.points[0].price), size.width - 4, a.y - 3, 'right', color);
          break;
        }
        case 'marker': {
          ctx.setLineDash([4, 3]);
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(size.width, a.y); ctx.stroke();
          ctx.setLineDash([]);
          ctx.beginPath(); ctx.arc(a.x, a.y, 3.5, 0, Math.PI * 2); ctx.fill();
          this._label(ctx, (d.text ? d.text + '  ' : '') + this._fmt(d.points[0].price), a.x + 6, a.y - 4, 'left', color);
          break;
        }
        case 'trendline': {
          if (!b) break;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          break;
        }
        case 'rect': {
          if (!b) break;
          const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y), w = Math.abs(b.x - a.x), h = Math.abs(b.y - a.y);
          ctx.globalAlpha = 0.15; ctx.fillRect(x, y, w, h); ctx.globalAlpha = 1; ctx.strokeRect(x, y, w, h);
          break;
        }
        case 'fib': {
          if (!b) break;
          const p1 = d.points[0].price, p2 = d.points[1].price;
          const x0 = Math.min(a.x, b.x), x1 = Math.max(a.x, b.x);
          ctx.setLineDash([2, 2]); ctx.globalAlpha = 0.6;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          ctx.setLineDash([]); ctx.globalAlpha = 1;
          for (const r of FIB_LEVELS) {
            const price = p2 + (p1 - p2) * r;
            const y = this.host.series().priceToCoordinate(price);
            if (y === null) continue;
            ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
            this._label(ctx, r.toFixed(3).replace(/0+$/, '').replace(/\.$/, '') + ' (' + this._fmt(price) + ')', x0 + 2, y - 3, 'left', color);
          }
          break;
        }
        case 'text': {
          ctx.font = '13px -apple-system, "Segoe UI", Roboto, Arial, sans-serif';
          ctx.textBaseline = 'middle';
          ctx.fillText(d.text || 'Text', a.x, a.y);
          if (selected) {
            const w = ctx.measureText(d.text || 'Text').width;
            ctx.setLineDash([3, 2]); ctx.strokeRect(a.x - 3, a.y - 10, w + 6, 20); ctx.setLineDash([]);
          }
          break;
        }
      }
      if (selected && d.kind !== 'text') {
        ctx.fillStyle = '#131722'; ctx.lineWidth = 1.5;
        for (const p of pts) { if (!p) continue; ctx.beginPath(); ctx.arc(d.kind === 'hline' ? size.width / 2 : p.x, p.y, 4, 0, Math.PI * 2); ctx.fill(); ctx.stroke(); }
      }
      ctx.restore();
    }

    _label(ctx, text, x, y, align, color) {
      ctx.save(); ctx.textAlign = align; ctx.fillStyle = color; ctx.fillText(text, x, y); ctx.restore();
    }

    // --- hit testing: returns {drawing, handle} handle = point index or -1 for body ---
    hitTest(x, y, width) {
      for (let i = this.drawings.length - 1; i >= 0; i--) {
        const d = this.drawings[i];
        const pts = d.points.map((p) => this.toXY(p));
        if (pts.some((p) => p === null)) continue;
        if (d.id === this.selectedId) {
          for (let k = 0; k < pts.length; k++) {
            const hx = d.kind === 'hline' ? width / 2 : pts[k].x;
            if (Math.hypot(hx - x, pts[k].y - y) <= HIT_PX + 2) return { drawing: d, handle: k };
          }
        }
        const [a, b] = pts;
        let hit = false;
        switch (d.kind) {
          case 'hline': hit = Math.abs(y - a.y) <= HIT_PX; break;
          case 'marker': hit = Math.abs(y - a.y) <= HIT_PX && x >= a.x - HIT_PX; break;
          case 'trendline': hit = distToSegment(x, y, a, b) <= HIT_PX; break;
          case 'rect': {
            const x0 = Math.min(a.x, b.x), x1 = Math.max(a.x, b.x), y0 = Math.min(a.y, b.y), y1 = Math.max(a.y, b.y);
            hit = x >= x0 - HIT_PX && x <= x1 + HIT_PX && y >= y0 - HIT_PX && y <= y1 + HIT_PX;
            break;
          }
          case 'fib': {
            const x0 = Math.min(a.x, b.x), x1 = Math.max(a.x, b.x);
            if (x < x0 - HIT_PX || x > x1 + HIT_PX) break;
            const p1 = d.points[0].price, p2 = d.points[1].price;
            hit = FIB_LEVELS.some((r) => { const yy = this.host.series().priceToCoordinate(p2 + (p1 - p2) * r); return yy !== null && Math.abs(yy - y) <= HIT_PX; });
            break;
          }
          case 'text': hit = x >= a.x - 4 && x <= a.x + 8 * Math.max(4, (d.text || '').length) && Math.abs(y - a.y) <= 11; break;
        }
        if (hit) return { drawing: d, handle: -1 };
      }
      return null;
    }

    static isTwoPoint(kind) { return TWO_POINT.has(kind); }
  }

  function distToSegment(px, py, a, b) {
    const dx = b.x - a.x, dy = b.y - a.y;
    const len2 = dx * dx + dy * dy;
    let t = len2 ? ((px - a.x) * dx + (py - a.y) * dy) / len2 : 0;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (a.x + t * dx), py - (a.y + t * dy));
  }

  window.DrawingLayer = DrawingLayer;
})();
