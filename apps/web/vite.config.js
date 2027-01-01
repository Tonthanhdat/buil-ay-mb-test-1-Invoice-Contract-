export default {
  server: {
    proxy: {
      "/sessions": "http://127.0.0.1:8000",
      "/samples": "http://127.0.0.1:8000",
    },
  },
};
