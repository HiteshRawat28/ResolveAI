import { expect, test } from "@playwright/test";

test("reviews, approves, and resolves the payment-captured order-missing scenario", async ({
  page,
}) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Incidents" })).toBeVisible();
  await page.getByLabel("Scenario seed").fill(String(Date.now()));
  await page.getByRole("button", { name: "Launch scenario" }).click();

  const workspace = page.getByTestId("incident-workspace");
  await expect(
    workspace.getByRole("heading", { name: "Payment captured, order missing" }),
  ).toBeVisible();
  await expect(workspace.locator(".incident-status strong")).toHaveText(
    "awaiting approval",
    { timeout: 30_000 },
  );
  await expect(workspace.getByLabel("Workflow recovery status")).toContainText(
    "paused",
  );
  await expect(workspace.getByLabel("Resolution plan review")).toContainText(
    "LOW CONFIDENCE PLAN",
  );
  await expect(
    workspace.getByRole("heading", { name: "Grounding sources" }),
  ).toBeVisible();
  await expect(
    workspace.getByText("runbook/order-recovery · v2").first(),
  ).toBeVisible();
  await expect(
    workspace.locator("#policy").getByText("create order"),
  ).toHaveCount(0);
  await workspace
    .getByLabel("Decision note")
    .fill("Evidence and bounded actions reviewed.");
  await workspace.getByRole("button", { name: "Approve plan" }).click();
  await expect(workspace.locator(".incident-status strong")).toHaveText(
    "resolved",
    {
      timeout: 30_000,
    },
  );
  await expect(
    workspace.getByLabel("Workflow recovery status").getByText("Succeeded"),
  ).toBeVisible();
  await workspace
    .getByRole("heading", { name: "Agent workflow" })
    .scrollIntoViewIfNeeded();
  await expect(
    workspace
      .getByLabel("Workflow node status")
      .getByText("Independent verifier"),
  ).toBeVisible();
  await expect(workspace.getByText("All invariants hold")).toBeVisible();
  await expect(workspace.getByText("Before resolution")).toBeVisible();
  await expect(workspace.getByText("Current state")).toBeVisible();
  await expect(workspace.getByText("create order").first()).toBeVisible();

  await page.getByRole("button", { name: "Benchmarks" }).click();
  await expect(
    page.getByRole("heading", { name: "System benchmark" }),
  ).toBeVisible({ timeout: 30_000 });
  await expect(
    page.getByRole("heading", { name: "Success and safety rates" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Scenario-level trace replay" }),
  ).toBeVisible();
  await expect(page.getByText("Resolution success")).toBeVisible();
});
