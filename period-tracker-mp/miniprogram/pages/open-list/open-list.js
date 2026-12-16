Page({
  data: {
    theme: 'light'
  },

  onLoad: function () {
    this.setData({ theme: getApp().globalData.theme });
    this.openList();
  },

  onShow: function () {
    var theme = getApp().globalData.theme;
    if (theme !== this.data.theme) this.setData({ theme: theme });
  },

  openList: function () {
    wx.switchTab({
      url: '/pages/list/list',
      fail: function () {
        wx.reLaunch({ url: '/pages/list/list' });
      }
    });
  }
});
