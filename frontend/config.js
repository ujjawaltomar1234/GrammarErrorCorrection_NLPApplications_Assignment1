const isLocalFrontend = [
    "localhost",
    "127.0.0.1"
].includes(window.location.hostname);

const productionApiBaseUrl = "https://grammarerrorcorrection-nlpapplications.onrender.com";

window.APP_CONFIG = {
    API_BASE_URL: isLocalFrontend
        ? "http://127.0.0.1:5000"
        : productionApiBaseUrl
};