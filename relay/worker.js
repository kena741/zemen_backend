import { relay } from "./relay.js";

export default { fetch: (request, env) => relay(request, env.ALLOWED_KEY_HASHES) };
