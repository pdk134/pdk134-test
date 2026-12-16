var Store = require('../../utils/store.js');
var Cloud = require('../../utils/cloud.js');
var Actions = require('../../utils/actions.js');
var Share = require('../../utils/share.js');

var DEFS = [
  { key: 'overdue', label: '⏰ 已逾期' },
  { key: 'today', label: '📌 今天' },
  { key: 'tomorrow', label: '明天' },
  { key: 'week', label: '本周稍后' },
  { key: 'later', label: '以后' },
  { key: 'done', label: '✅ 已完成' }
];

Page(Object.assign({
  data: {
    theme: 'light',
    statTodo: 0, statDone: 0, statRate: '–', headerSub: '',
    groups: [], collapsedGroups: { done: true },
    swipeOpenPath: '', deferForId: '', deferDays: 1,
    editorVisible: false, editorTask: null, editorDate: '', selectedDate: ''
  },

  onShareAppMessage: function (res) {
    return Share.appMessage('list', res && res.from);
  },

  onShareTimeline: function () {
    return Share.timeline('list');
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
    this.setData({ deferForId: '', deferDays: 1 });
    this.refresh();
  },

  refresh: function () {
    var today = Store.todayStr();
    var tomorrow = Store.fmtDate(Store.addDays(Store.parseDate(today), 1));
    var weekEnd = Store.fmtDate(Store.addDays(Store.parseDate(today), 6));
    var g = { overdue: [], today: [], tomorrow: [], week: [], later: [], done: [] };

    Store.all().forEach(function (t) {
      if (t.status === 'done') { g.done.push(t); return; }
      if (t.due_date < today) g.overdue.push(t);
      else if (t.due_date === today) g.today.push(t);
      else if (t.due_date === tomorrow) g.tomorrow.push(t);
      else if (t.due_date <= weekEnd) g.week.push(t);
      else g.later.push(t);
    });
    var byDue = function (a, b) { return a.due_date < b.due_date ? -1 : 1; };
    Object.keys(g).forEach(function (k) { g[k].sort(byDue); });
    g.done.sort(function (a, b) { return (a.completed_at || '') > (b.completed_at || '') ? -1 : 1; });

    var groups = [], self = this;
    DEFS.forEach(function (def) {
      var list = g[def.key];
      if (!list.length) return;
      var gi = groups.length;
      var collapsible = list.length > 3;
      var collapsed = collapsible && !!self.data.collapsedGroups[def.key];
      groups.push({
        key: def.key, label: def.label, count: list.length,
        collapsible: collapsible, collapsed: collapsed,
        tasks: (collapsed ? list.slice(0, 3) : list).map(function (t, ti) {
          var v = Actions.vm(t);
          v.x = 0;
          v.moving = false;
          v.path = 'groups[' + gi + '].tasks[' + ti + '].x';
          return v;
        })
      });
    });

    var st = Store.stats();
    var n = st.todoToday + st.overdue;
    this.setData({
      statTodo: st.todoToday, statDone: st.doneToday,
      statRate: st.weekRate === null ? '–' : st.weekRate + '%',
      headerSub: n > 0
        ? '今天还有 ' + n + ' 件事' + (st.overdue ? '（' + st.overdue + ' 件逾期）' : '')
        : '今天没有安排，享受吧 ✨',
      groups: groups,
      swipeOpenPath: '',
      selectedDate: today
    });
  },

  /* 清单页没有快速输入框：记下任务 id，切到日历页后由它回填到新建输入框 */
  startQuickEdit: function (id) {
    if (!Store.get(id)) return;
    getApp().globalData.pendingEditId = id;
    wx.switchTab({ url: '/pages/calendar/calendar' });
  },

  toggleGroup: function (e) {
    var key = e.currentTarget.dataset.group;
    if (!key) return;
    var map = Object.assign({}, this.data.collapsedGroups);
    map[key] = !map[key];
    this.setData({ collapsedGroups: map });
    this.refresh();
  },
  expandGroup: function (e) {
    var key = e.currentTarget.dataset.group;
    if (!key) return;
    var map = Object.assign({}, this.data.collapsedGroups);
    map[key] = false;
    this.setData({ collapsedGroups: map });
    this.refresh();
  }
}, Actions.createHandlers()));
