var Store = require('../../utils/store.js');
var Cloud = require('../../utils/cloud.js');
var Actions = require('../../utils/actions.js');
var Remind = require('../../utils/remind.js');
var Share = require('../../utils/share.js');

var WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];

function pad2(n) { return n < 10 ? '0' + n : String(n); }
/* 北京时间（UTC+8），与云函数 beijingDate() 对齐 */
function beijingNow() { return new Date(Date.now() + 8 * 3600 * 1000); }
function beijingDateStr(d) {
  return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate());
}

Page(Object.assign({
  data: {
    theme: 'light',
    viewYear: 0, viewMonth: 0,
    monthTitle: '', pickerValue: '',
    weekNames: ['一', '二', '三', '四', '五', '六', '日'],
    blanks: [], days: [],
    selectedDate: '', dayTitle: '', dayCount: '', dayTasks: [],
    quickValue: '', quickTime: '',
    beforeValues: [0, 5, 10, 15, 30, 60, 120, 1440],
    beforeLabels: ['到点提醒', '提前 5 分钟', '提前 10 分钟', '提前 15 分钟', '提前 30 分钟', '提前 1 小时', '提前 2 小时', '提前 1 天'],
    beforeIndex: 0,
    swipeOpenPath: '',
    editorVisible: false, editorTask: null, editorDate: '',
    askTimeVisible: false, askTimeTitle: '', askTimeValue: ''
  },

  onShareAppMessage: function (res) {
    return Share.appMessage('calendar', res && res.from);
  },

  onShareTimeline: function () {
    return Share.timeline('calendar');
  },

  onLoad: function () {
    this.setData({ theme: getApp().globalData.theme });
    Cloud.onChange(function () { this.refresh(); }.bind(this));
    Cloud.init().then(function () { this.refresh(); }.bind(this));
    this.refresh();
  },

  onShow: function () {
    var t = getApp().globalData.theme;
    if (t !== this.data.theme) this.setData({ theme: t });
    if (Cloud.state().cloudReady) Cloud.pull(true);
    this.refresh();
  },

  refresh: function () {
    var y = this.data.viewYear || new Date().getFullYear();
    var m = this.data.viewMonth || (new Date().getMonth() + 1);
    var selected = this.data.selectedDate || Store.todayStr();
    this.setData({ selectedDate: selected });
    this.renderCalendar(y, m, selected);
    this.renderDay(selected);
  },

  renderCalendar: function (y, m, selected) {
    var daysInMonth = new Date(y, m, 0).getDate();
    var first = new Date(y, m - 1, 1);
    var offset = first.getDay() - 1;
    if (offset < 0) offset = 6;
    var blanks = [];
    for (var i = 0; i < offset; i++) blanks.push(i);

    var today = Store.todayStr(), days = [], d, s, list, todo, overdue, cls;
    for (d = 1; d <= daysInMonth; d++) {
      s = y + '-' + pad2(m) + '-' + pad2(d);
      list = Store.onDate(s);
      todo = list.filter(function (t) { return t.status === 'todo'; }).length;
      overdue = list.filter(function (t) { return Store.isOverdue(t); }).length;
      cls = [];
      if (s === today) cls.push('today');
      if (s === selected) cls.push('selected');
      if (overdue > 0) cls.push('has-overdue');
      else if (todo > 0) cls.push('has-todo');
      else if (list.length > 0) cls.push('has-done');
      days.push({
        date: s, num: d, cls: cls.join(' '),
        badge: todo > 0 ? String(todo) : '',
        dot: todo === 0 && list.length > 0
      });
    }
    this.setData({
      viewYear: y, viewMonth: m,
      monthTitle: y + ' 年 ' + m + ' 月',
      pickerValue: y + '-' + pad2(m),
      blanks: blanks, days: days
    });
  },

  renderDay: function (s) {
    var d = Store.parseDate(s);
    var list = Store.onDate(s);
    var todo = list.filter(function (t) { return t.status === 'todo'; });
    var done = list.filter(function (t) { return t.status === 'done'; });
    todo.sort(function (a, b) { return a.created_at < b.created_at ? -1 : 1; });
    done.sort(function (a, b) { return (a.completed_at || '') < (b.completed_at || '') ? 1 : -1; });
    this.setData({
      dayTitle: (d.getMonth() + 1) + '月' + d.getDate() + '日 · ' + WEEK[d.getDay()] +
        (s === Store.todayStr() ? '（今天）' : ''),
      dayCount: list.length ? (todo.length + ' 待办 · ' + done.length + ' 完成') : '',
      dayTasks: todo.concat(done).map(function (t, i) {
        var v = Actions.vm(t);
        v.x = 0;
        v.moving = false;
        v.path = 'dayTasks[' + i + '].x';
        return v;
      }),
      swipeOpenPath: ''
    });
  },

  /* 跳到某年某月：选中日若不在目标月，自动落到该月（本月取今天，其它月取 1 号） */
  jumpMonth: function (y, m) {
    var sel = Store.parseDate(this.data.selectedDate);
    var same = (sel.getFullYear() === y && sel.getMonth() === m - 1);
    if (!same) {
      var t = Store.parseDate(Store.todayStr());
      var nd = (t.getFullYear() === y && t.getMonth() === m - 1) ? t : new Date(y, m - 1, 1);
      this.setData({ selectedDate: Store.fmtDate(nd) });
    }
    this.renderCalendar(y, m, this.data.selectedDate);
    this.renderDay(this.data.selectedDate);
  },

  /* 顶部月份标题 -> 微信原生年月选择器 */
  onPickMonth: function (e) {
    var raw = (e && e.detail && e.detail.value) || '';
    var v = String(raw).split('-');
    var y = parseInt(v[0], 10), m = parseInt(v[1], 10);
    if (!y || !m) return;
    this.jumpMonth(y, m);
  },

  prevMonth: function () {
    var y = this.data.viewYear, m = this.data.viewMonth - 1;
    if (m < 1) { m = 12; y--; }
    this.jumpMonth(y, m);
  },
  nextMonth: function () {
    var y = this.data.viewYear, m = this.data.viewMonth + 1;
    if (m > 12) { m = 1; y++; }
    this.jumpMonth(y, m);
  },
  selectDate: function (e) {
    var s = e.currentTarget.dataset.date;
    this.setData({ selectedDate: s });
    this.renderCalendar(this.data.viewYear, this.data.viewMonth, s);
    this.renderDay(s);
    Remind.ensureAuth();
  },
  onQuickInput: function (e) { this.setData({ quickValue: e.detail.value }); },
  onQuickTime: function (e) { this.setData({ quickTime: e.detail.value }); },
  onQuickBefore: function (e) { this.setData({ beforeIndex: Number(e.detail.value) || 0 }); },

  /* 真正落库一次新建；forceAuth=true 时跳过节流立刻申请订阅额度（当天即将到点的任务用） */
  createOne: function (title, due, tm, before, forceAuth) {
    Store.create({ title: title, due: due, time: tm, before: before });
    this.setData({ quickValue: '', quickTime: '', beforeIndex: 0 });
    wx.showToast({
      title: tm ? '已添加，将按时提醒' : '已添加',
      icon: 'none', duration: 1200
    });
    Actions.change(this);
    if (due >= Store.todayStr()) Remind.ensureAuth(!!forceAuth);
  },

  /* ＋ / 回车：给选中日期快速新建一条待办 */
  quickAdd: function () {
    var v = (this.data.quickValue || '').trim();
    if (!v) return;
    var tm = this.data.quickTime;
    var before = this.data.beforeValues[this.data.beforeIndex] || 0;
    // 当天 8 点后新建、又没设具体时间：会错过 8:00 汇总，让用户选个提醒时刻
    var bj = beijingNow();
    if (!tm && this.data.selectedDate === beijingDateStr(bj) && bj.getUTCHours() >= 8) {
      var mins = bj.getUTCHours() * 60 + bj.getUTCMinutes() + 120; // 默认 2 小时后
      if (mins > 23 * 60 + 59) mins = 23 * 60 + 59;
      var def = pad2(Math.floor(mins / 60)) + ':' + pad2(mins % 60);
      this._pendingAsk = { title: v, due: this.data.selectedDate };
      this.setData({
        askTimeVisible: true,
        askTimeTitle: v.length > 16 ? v.slice(0, 16) + '…' : v,
        askTimeValue: def
      });
      return;
    }
    this.createOne(v, this.data.selectedDate, tm, before);
  },

  onAskTimeChange: function (e) { this.setData({ askTimeValue: e.detail.value }); },
  onAskTimeClose: function () { this.setData({ askTimeVisible: false }); },
  onAskTimeConfirm: function () {
    var p = this._pendingAsk || {};
    var hm = this.data.askTimeValue;
    var bj = beijingNow();
    var nowMins = bj.getUTCHours() * 60 + bj.getUTCMinutes();
    var parts = String(hm || '').split(':');
    var selMins = (Number(parts[0]) || 0) * 60 + (Number(parts[1]) || 0);
    if (selMins <= nowMins) {
      wx.showToast({ title: '请选一个晚于现在的时刻', icon: 'none', duration: 1500 });
      return;
    }
    // 用户选的就是提醒时刻本身，用「到点提醒」(before=0)，remind_at = 到期日 + 该时刻
    this.setData({ askTimeVisible: false });
    this.createOne(p.title, p.due, hm, 0, true);
  }
}, Actions.createHandlers()));
