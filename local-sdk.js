/*
 * 本地 CSV 数据适配层
 * ------------------------------------------------------------------
 * 页面 HTML 的业务代码完全不需要改动：它仍然通过
 *   window.__SMART_PAGE__.database.query / addRecord
 * 读写数据，只是这两个方法在这里被转发到本机 server.py 提供的
 * HTTP 接口，由 server.py 直接读写电脑上的 CSV 文件。
 *
 * 与线上 SDK 的返回结构保持一致：
 *   query     -> { results: [...], nextCursor, hasMore }
 *   addRecord -> Promise，成功 resolve {}
 * ------------------------------------------------------------------
 */
(function () {
  "use strict";

  function request(url, options) {
    return fetch(url, options).then(function (r) {
      if (!r.ok) throw new Error("本地服务返回 " + r.status);
      return r.json();
    });
  }

  var database = {
    query: function (params) {
      params = params || {};
      var qs = "?pageSize=" + encodeURIComponent(params.pageSize || 50);
      if (params.startCursor) qs += "&startCursor=" + encodeURIComponent(params.startCursor);
      if (params.sorts && params.sorts.length) qs += "&sorts=" + encodeURIComponent(JSON.stringify(params.sorts));
      if (params.filter) qs += "&filter=" + encodeURIComponent(JSON.stringify(params.filter));
      return request("/api/records" + qs);
    },

    addRecord: function (params) {
      return request("/api/records", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ properties: (params && params.properties) || {} })
      }).then(function () { return {}; });
    },

    getSchema: function () {
      return request("/api/schema");
    },

    // 本地版由本页自己写入，无需订阅外部变更；保留同名方法以兼容原页面
    onUpdated: function () {}
  };

  window.__SMART_PAGE__ = window.__SMART_PAGE__ || {};
  window.__SMART_PAGE__.database = database;
})();
