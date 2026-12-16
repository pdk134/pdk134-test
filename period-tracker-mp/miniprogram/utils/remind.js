var CFG = require('../config.js');

var ENABLED_KEY = 'taskList.mp.remindEnabled';
var STATE_KEY = 'taskList.mp.remindAuth';

// 续期节奏：两次申请至少隔 90 分钟，每天最多 4 次；
// 累计授权成功 3 次以上（说明用户勾了「总是保持以上选择」，调用不再弹窗）放宽到 8 次。
var GAP_MS = 90 * 60 * 1000;
var CAP_DEFAULT = 4;
var CAP_TRUSTED = 8;
var TRUST_ACCEPT = 3;

/** 默认开启；关闭后不再申请订阅授权 */
function enabled() {
  try { return wx.getStorageSync(ENABLED_KEY) !== false; } catch (e) { return true; }
}
function setEnabled(v) {
  try { wx.setStorageSync(ENABLED_KEY, !!v); } catch (e) {}
}

function readState() {
  try { return wx.getStorageSync(STATE_KEY) || {}; } catch (e) { return {}; }
}
function writeState(s) {
  try { wx.setStorageSync(STATE_KEY, s); } catch (e) {}
}
function dayKey() {
  var d = new Date();
  var p = function (n) { return n < 10 ? '0' + n : String(n); };
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

/** develop / trial / release，发给云函数用于记录提醒点击后应跳哪个版本 */
function currentEnvVersion() {
  try {
    var info = wx.getAccountInfoSync();
    return (info && info.miniProgram && info.miniProgram.envVersion) || 'release';
  } catch (e) {
    return 'release';
  }
}

/** 订阅授权成功后记录当前版本；云函数发提醒时按这个版本自适应跳转 */
function saveSubscribeState() {
  if (!wx.cloud || !wx.cloud.callFunction) return Promise.resolve(false);
  return wx.cloud.callFunction({
    name: 'remind',
    data: { action: 'saveState', envVersion: currentEnvVersion() }
  }).then(function () {
    return true;
  }).catch(function (e) {
    console.warn('[remind] 记录订阅版本失败', e);
    return false;
  });
}

/**
 * 一次性订阅：一次授权只能收一条提醒，额度用完微信就直接拒发。
 * 所以除了新建任务，用户点日期、完成/推迟/编辑任务等操作时也顺手补一次额度。
 * 微信要求必须由用户点击触发，因此只能在事件回调里同步调用（内部全部是同步读写）。
 *
 * 已勾选「总是保持以上选择」的用户不会看到弹窗，额度静默累积；
 * 没勾选的会按上面的节流节奏偶尔弹一次，不至于每次点击都打扰。
 *
 * @param {boolean} force 用户主动开启提醒时传 true，跳过节流
 * @returns {boolean} 本次是否真的发起了申请
 */
function ensureAuth(force) {
  if (!enabled() || !CFG.REMIND_TMPL_ID || !wx.requestSubscribeMessage) return false;

  var st = readState();
  if (st.blocked && !force) return false;   // 用户在微信里关掉了订阅消息总开关

  var now = Date.now();
  var today = dayKey();
  if (st.day !== today) { st.day = today; st.count = 0; }
  if (!force) {
    var cap = (st.accepted || 0) >= TRUST_ACCEPT ? CAP_TRUSTED : CAP_DEFAULT;
    if ((st.count || 0) >= cap) return false;
    if (st.last && now - st.last < GAP_MS) return false;
  }
  st.last = now;
  st.count = (st.count || 0) + 1;
  writeState(st);

  wx.requestSubscribeMessage({
    tmplIds: [CFG.REMIND_TMPL_ID],
    success: function (res) {
      var s = readState();
      var r = res && res[CFG.REMIND_TMPL_ID];
      if (r === 'accept') {
        s.accepted = (s.accepted || 0) + 1;
        saveSubscribeState();
      } else if (r === 'ban') s.blocked = true;
      else s.denied = (s.denied || 0) + 1;
      writeState(s);
      if (r !== 'accept') console.warn('[remind] 未获得订阅授权', r);
    },
    fail: function (e) {
      // 20004 = 用户关闭了订阅消息总开关，之后别再反复弹
      if (e && e.errCode === 20004) {
        var s2 = readState();
        s2.blocked = true;
        writeState(s2);
      }
      console.warn('[remind] 订阅申请失败', e);
    }
  });
  return true;
}

/** 兼容旧调用点（新建任务） */
function requestAuth() {
  return ensureAuth();
}

/** 「我的」页展示用：今日已续期次数、累计授权成功次数、是否被系统屏蔽 */
function status() {
  var s = readState();
  return {
    count: s.day === dayKey() ? (s.count || 0) : 0,
    accepted: s.accepted || 0,
    blocked: !!s.blocked
  };
}

module.exports = {
  enabled: enabled,
  setEnabled: setEnabled,
  ensureAuth: ensureAuth,
  requestAuth: requestAuth,
  status: status
};
