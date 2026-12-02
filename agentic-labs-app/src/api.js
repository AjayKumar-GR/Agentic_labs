// Thin fetch wrapper. Every lab service answers {error: "..."} on failure.
export class ApiError extends Error {}

async function request(lab, path, options = {}) {
  let res;
  try {
    res = await fetch(`/api/${lab}${path}`, options);
  } catch {
    throw new ApiError("Cannot reach the server. Check that the app was started with `npm start`.");
  }
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    if (res.status >= 502 && res.status <= 504 && !data)
      throw new ApiError(`The ${lab.replace("lab", "Lab ")} service is not running. Check the terminal where you ran \`npm start\`.`);
    throw new ApiError(data?.error || `Request failed (${res.status}).`);
  }
  return data;
}

export const api = {
  get: (lab, path) => request(lab, path),
  post: (lab, path, body = {}) =>
    request(lab, path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }),
  upload: (lab, path, file, field = "file") => {
    const form = new FormData();
    form.append(field, file);
    return request(lab, path, { method: "POST", body: form });
  },
  fileUrl: (lab, path) => `/api/${lab}${path}`,
};

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
