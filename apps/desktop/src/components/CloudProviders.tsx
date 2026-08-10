import { useState } from "react";
import type { ServerEvent } from "../types";
import type { HarnessClient } from "../ws";

const DEFAULT_CONTEXT_WINDOW = 128_000;

interface ClientProps {
  client: HarnessClient;
}

export function AzureOpenAI({ client }: ClientProps) {
  const [endpoint, setEndpoint] = useState("");
  const [account, setAccount] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const [deployments, setDeployments] = useState<string[] | null>(null);
  const [listing, setListing] = useState(false);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  function signIn() {
    setSigningIn(true);
    setError(null);
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "azure_login_ok" && event.type !== "error") return;
      off();
      setSigningIn(false);
      if (event.type === "azure_login_ok") setAccount(event.account);
      else setError(event.message);
    });
    client.azureLogin();
  }

  function listDeployments() {
    setListing(true);
    setError(null);
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "azure_deployments" && event.type !== "error") return;
      off();
      setListing(false);
      if (event.type === "azure_deployments") setDeployments(event.deployments);
      else setError(event.message);
    });
    client.azureListDeployments(endpoint.trim());
  }

  function addDeployment(name: string) {
    client.addModel({
      id: `azure/${name}`,
      provider: "azure_openai",
      model: name,
      base_url: endpoint.trim(),
      context_window: DEFAULT_CONTEXT_WINDOW,
      native_tools: true,
      structured_output: true,
      extra: { deployment: name },
    });
    setAdded((prev) => new Set(prev).add(name));
  }

  return (
    <div className="cloud-provider">
      <h3>Azure OpenAI</h3>
      <p className="muted">
        Signs you in with your Microsoft account (Entra ID) instead of a static key. Your identity must have
        access to the Azure OpenAI resource below.
      </p>
      <div className="cloud-provider-row">
        {!account ? (
          <button onClick={signIn} disabled={signingIn}>
            {signingIn ? "Opening browser…" : "Sign in with Microsoft"}
          </button>
        ) : (
          <span className="cloud-provider-account">Signed in as {account}</span>
        )}
      </div>
      <div className="cloud-provider-row">
        <input
          type="text"
          placeholder="https://my-resource.openai.azure.com"
          value={endpoint}
          onChange={(e) => setEndpoint(e.target.value)}
        />
        <button onClick={listDeployments} disabled={!account || !endpoint.trim() || listing}>
          {listing ? "Listing…" : "List deployments"}
        </button>
      </div>
      {error && <p className="add-model-status add-model-error">{error}</p>}
      {deployments && (
        <ul className="cloud-provider-list">
          {deployments.length === 0 && <li className="muted">No deployments found on this resource.</li>}
          {deployments.map((name) => (
            <li key={name}>
              <span>{name}</span>
              <button disabled={added.has(name)} onClick={() => addDeployment(name)}>
                {added.has(name) ? "Added" : "Add"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function AwsBedrock({ client }: ClientProps) {
  const [startUrl, setStartUrl] = useState("");
  const [region, setRegion] = useState("us-east-1");
  const [useDefaultCreds, setUseDefaultCreds] = useState(false);
  const [signingIn, setSigningIn] = useState(false);
  const [verification, setVerification] = useState<{ uri: string; code: string } | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  const [accounts, setAccounts] = useState<{ account_id: string; account_name: string }[] | null>(null);
  const [accountId, setAccountId] = useState("");
  const [roles, setRoles] = useState<string[] | null>(null);
  const [roleName, setRoleName] = useState("");
  const [models, setModels] = useState<{ model_id: string; model_name: string }[] | null>(null);
  const [listing, setListing] = useState(false);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  function signIn() {
    setSigningIn(true);
    setError(null);
    setVerification(null);
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type === "aws_sso_verification") {
        setVerification({ uri: event.verification_uri, code: event.user_code });
        return;
      }
      if (event.type !== "aws_sso_login_ok" && event.type !== "error") return;
      off();
      setSigningIn(false);
      if (event.type === "aws_sso_login_ok") {
        setSignedIn(true);
        setVerification(null);
      } else {
        setError(event.message);
      }
    });
    client.awsSsoLogin(startUrl.trim(), region.trim());
  }

  function listAccounts() {
    setError(null);
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "aws_accounts" && event.type !== "error") return;
      off();
      if (event.type === "aws_accounts") setAccounts(event.accounts);
      else setError(event.message);
    });
    client.awsListAccounts(startUrl.trim(), region.trim());
  }

  function pickAccount(id: string) {
    setAccountId(id);
    setRoles(null);
    setRoleName("");
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "aws_roles" && event.type !== "error") return;
      off();
      if (event.type === "aws_roles") setRoles(event.roles);
      else setError(event.message);
    });
    client.awsListRoles(startUrl.trim(), region.trim(), id);
  }

  function listModels() {
    setListing(true);
    setError(null);
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "aws_models" && event.type !== "error") return;
      off();
      setListing(false);
      if (event.type === "aws_models") setModels(event.models);
      else setError(event.message);
    });
    if (useDefaultCreds) {
      client.awsListModels(region.trim());
    } else {
      client.awsListModels(region.trim(), { startUrl: startUrl.trim(), accountId, roleName });
    }
  }

  function addModel(modelId: string, modelName: string) {
    const harnessId = `bedrock/${modelId.replace(/[.:]/g, "-")}`;
    client.addModel({
      id: harnessId,
      provider: "bedrock",
      model: modelId,
      context_window: DEFAULT_CONTEXT_WINDOW,
      native_tools: true,
      structured_output: true,
      extra: useDefaultCreds
        ? { region: region.trim() }
        : { region: region.trim(), sso_start_url: startUrl.trim(), sso_account_id: accountId, sso_role_name: roleName },
    });
    setAdded((prev) => new Set(prev).add(modelId));
    void modelName;
  }

  const readyToListModels = useDefaultCreds ? region.trim() : signedIn && accountId && roleName;

  return (
    <div className="cloud-provider">
      <h3>AWS Bedrock</h3>
      <p className="muted">
        Signs you in via AWS IAM Identity Center (SSO) instead of a static key. The start URL and region come
        from your AWS administrator.
      </p>
      <label className="add-model-checkbox">
        <input
          type="checkbox"
          checked={useDefaultCreds}
          onChange={(e) => setUseDefaultCreds(e.target.checked)}
        />
        I already have AWS credentials configured (env vars / ~/.aws) -- skip sign-in
      </label>
      {!useDefaultCreds && (
        <>
          <div className="cloud-provider-row">
            <input
              type="text"
              placeholder="https://my-org.awsapps.com/start"
              value={startUrl}
              onChange={(e) => setStartUrl(e.target.value)}
            />
            <input
              type="text"
              placeholder="us-east-1"
              value={region}
              onChange={(e) => setRegion(e.target.value)}
            />
            {!signedIn && (
              <button onClick={signIn} disabled={signingIn || !startUrl.trim() || !region.trim()}>
                {signingIn ? "Waiting for confirmation…" : "Sign in with AWS SSO"}
              </button>
            )}
          </div>
          {verification && (
            <p className="muted">
              Confirm in your browser (opened automatically) -- code <strong>{verification.code}</strong>. If it
              didn&rsquo;t open,{" "}
              <a href={verification.uri} target="_blank" rel="noreferrer">
                click here
              </a>
              .
            </p>
          )}
          {signedIn && !accounts && (
            <div className="cloud-provider-row">
              <span className="cloud-provider-account">Signed in</span>
              <button onClick={listAccounts}>List accounts</button>
            </div>
          )}
          {accounts && (
            <div className="cloud-provider-row">
              <select value={accountId} onChange={(e) => pickAccount(e.target.value)}>
                <option value="">Select an account…</option>
                {accounts.map((a) => (
                  <option key={a.account_id} value={a.account_id}>
                    {a.account_name} ({a.account_id})
                  </option>
                ))}
              </select>
              {roles && (
                <select value={roleName} onChange={(e) => setRoleName(e.target.value)}>
                  <option value="">Select a role…</option>
                  {roles.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}
        </>
      )}
      <div className="cloud-provider-row">
        <button onClick={listModels} disabled={!readyToListModels || listing}>
          {listing ? "Listing…" : "List Bedrock models"}
        </button>
      </div>
      {error && <p className="add-model-status add-model-error">{error}</p>}
      {models && (
        <ul className="cloud-provider-list">
          {models.length === 0 && <li className="muted">No foundation models found in this region.</li>}
          {models.map((m) => (
            <li key={m.model_id}>
              <span>{m.model_name}</span>
              <button disabled={added.has(m.model_id)} onClick={() => addModel(m.model_id, m.model_name)}>
                {added.has(m.model_id) ? "Added" : "Add"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
