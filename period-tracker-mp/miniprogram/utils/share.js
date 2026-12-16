var CFG = require('../config.js');

var SHARE_TITLES = {
  calendar: '清单月记：把待办和月记放在一起',
  list: '我的待办清单，今天还没做完的事都在这里',
  period: '清单月记：经期记录、症状心情和周期预测',
  me: '推荐一个轻量的待办清单 + 月记小工具',
  about: '清单月记：待办清单、经期记录和提醒'
};

var SHARE_PATHS = {
  calendar: '/pages/calendar/calendar',
  list: '/pages/list/list',
  period: '/pages/period/period',
  me: '/pages/me/me',
  about: '/pages/about/about'
};

function titleFor(page) {
  return SHARE_TITLES[page] || (CFG.APP_NAME + '：待办清单和月记小工具');
}

function pathFor(page) {
  return SHARE_PATHS[page] || SHARE_PATHS.calendar;
}

/** 转发给好友 / 群聊 */
function appMessage(page, from) {
  var suffix = '?from=share';
  if (from === 'button') suffix += '&via=button';
  else if (from === 'menu') suffix += '&via=menu';
  return {
    title: titleFor(page),
    path: pathFor(page) + suffix
  };
}

/** 分享到朋友圈；query 不要带前导问号 */
function timeline(page) {
  return {
    title: titleFor(page),
    query: 'from=timeline'
  };
}

module.exports = {
  appMessage: appMessage,
  timeline: timeline
};
