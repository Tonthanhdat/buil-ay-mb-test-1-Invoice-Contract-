export default {
  server: {
    proxy: {
      "/me": "http://127.0.0.1:8000",
      "/sessions": "http://127.0.0.1:8000",
      "/samples": "http://127.0.0.1:8000",
    },
  },
};
