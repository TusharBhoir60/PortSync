# R4 operational management

The workspace adds role-specific actions to the existing record lists and details. The API remains authoritative for references, versions, occupancy, and audit history. Use local time in the date fields. Requests send offset-aware timestamps.

## Implemented API matrix

Paths below are relative to `/api`. Record lists return a paginated `Page` of the read schema. Create returns the read schema with HTTP 201, patch returns it with HTTP 200, and delete or cancellation returns HTTP 204.

| Record and route | Write role | Request and response schemas | Version and restrictions | Frontend service |
|---|---|---|---|---|
| Vessel `/vessels` and `/{id}` | `PORT_OPERATOR` | `VesselCreate` and `VesselUpdate` accept IMO identifier and name. `VesselRead` returns both plus ID. | No version header. IMO is unique. A linked visit prevents deletion. | `createVessel`, `updateVessel`, `deleteVessel` |
| Visit `/visits` and `/{id}` | `PORT_OPERATOR` | `VesselVisitCreate` and `VesselVisitUpdate` accept vessel ID, ETA, ATA, departure, cargo type and a schema status. `VesselVisitRead` adds ID and version. | PATCH and DELETE require `If-Match`. Vessel must exist and departure requires ATA no later than departure. The UI starts visits at `APPROACHING`. The API permits cancellation from `APPROACHING`, `WAITING`, `DOCKED` and `OPERATING`. | `createVisit`, `updateVisit`, `cancelVisit` |
| Container `/containers` and `/{id}` | `YARD_OPERATOR` for registration and cargo/location fields. `CUSTOMS_DISPATCH` for standalone clearance. | `ContainerCreate` and `ContainerUpdate` accept container type, size, weight, cargo category, origin, destination, visit and yard-slot references. Creation also accepts an ID. The API schemas include status and clearance. `ContainerRead` returns status, clearance and version. | PATCH and DELETE require `If-Match`. Registration defaults to `WAITING` with `PENDING` clearance. UI edits retain material status. Clearance accepts `PENDING`, `CLEARED` and `HELD`. A null yard slot removes assignment. The API checks occupancy, capacity and existing references. Backend deletion requires no job or dispatch references and is outside the R4 UI. | `createContainer`, `updateContainer`. The pre-existing `deleteContainer` remains available to code. |
| Yard slot `/yard` and `/{id}` | `YARD_OPERATOR` | `YardSlotCreate` accepts ID, block, position and capacity. `YardSlotUpdate` accepts the latter three. `YardSlotRead` also returns occupancy. | No version header. The API checks capacity against persisted occupancy and rejects deleting an occupied or referenced slot. The UI never sends `occupied`. | `createYardSlot`, `updateYardSlot`, `deleteYardSlot` |
| Job `/jobs` and `/{id}` | `PORT_OPERATOR` | `JobCreate` accepts container ID, origin, destination, release, deadline and initial status. `JobUpdate` additionally supports readiness and completion timestamps. `JobRead` includes ID, version and timestamps. | PATCH and DELETE require `If-Match`. Deadline follows release and the container must exist. The database allows one open job per container. The UI creates `PENDING` jobs and exposes readiness separately. The API permits cancellation from `PENDING`, `PLANNED`, `ACTIVE` and `HELD`. | `createJob`, `updateJob`, `cancelJob` |
| Dispatch `/dispatches` and `/{id}` | `CUSTOMS_DISPATCH` | `DispatchCreate` and `DispatchUpdate` accept container, mode, bay, destination, planned and actual times, and status. `DispatchRead` adds ID. | No version header. The container must exist. A rail bay is optional under the current contract and must be type `RAIL_BAY` if supplied for rail. UI creation, editing and cancellation apply to pending dispatches. | `createDispatch`, `updateDispatch`, `cancelDispatch` |
| Resource `/resources` and `/{id}` | `ADMIN` | `ResourceCreate` accepts ID and type plus status, health percentage, fuel percentage and position. `ResourceUpdate` accepts the latter four. `ResourceRead` includes version. | PATCH and DELETE require `If-Match`. IDs and types are immutable after creation. Existing operational or scheduling references can prevent deletion. The management route requires ADMIN. The terminal continues to read state through its existing API and event stream. | Existing `listResources`, plus `getResource`, `createResource`, `updateResource`, `deleteResource` |
| Requirement `/jobs/{id}/resource-requirements` and `/{requirement_id}` | `PORT_OPERATOR` | `JobResourceRequirementCreate` takes capability ID, role code and operation code. `JobResourceRequirementRead` adds requirement and job IDs plus capability code. | POST and DELETE require job `If-Match` and increment job version. Job must be pending and capability must be active. The UI adds one configuration at a time and can remove existing requirements. | `listJobRequirements`, `addJobRequirement`, `removeJobRequirement` |

The general resource API can read assets for any authenticated user. The ADMIN restriction applies to the resource management page and writes. The R4 forms reuse the active capability list to attach a job requirement. The existing configuration APIs below remain available for administration. R2 provisions the academic links, availability, and draft duration profile.

| Configuration API | Write contract |
|---|---|
| POST and PATCH `/operations/scheduling/capabilities` | `ADMIN`. `CapabilityCreate` takes code and description. `CapabilityUpdate` takes description and active flag. Both return `CapabilityRead`. |
| POST `/resources/{id}/capabilities`, DELETE `/resources/{id}/capabilities/{link_id}` | `ADMIN`. `ResourceCapabilityCreate` takes capability ID, start, end and source. Create returns `ResourceCapabilityRead`. Delete revokes an active link. |
| POST `/resources/{id}/availability-windows`, POST `/resources/{id}/availability-windows/{window_id}/cancel` | `ADMIN`. `ResourceAvailabilityCreate` takes start, end, kind and source. Both return `ResourceAvailabilityRead`. Active windows cannot overlap. |
| POST `/operations/scheduling/duration-profiles`, POST `/operations/scheduling/duration-profiles/{id}/approve` or `/revoke` | `ADMIN`. `DurationProfileCreate` takes capability, operation and role, duration value and unit, effective range and provenance. All return `DurationProfileRead`. Approval requires a draft measured or approved-study profile. The synthetic draft stays under the separate academic eligibility policy. |

These administration calls do not require `If-Match`. The job requirement calls in the main matrix use the job version.

## Academic workflow

1. As the port operator, create a vessel and register a visit. Use a current ETA and keep the visit nonterminal for the scheduling walkthrough.
2. As the yard operator, create an empty slot and register a container. Select the visit and an available yard slot. The slot option shows persisted occupied and capacity counts. Edit the container to reassign it or select **None** to clear its assignment.
3. As customs dispatch, open the same container and use **Change clearance** to select `CLEARED`.
4. As the port operator, use that cleared waiting container to **Create job**. Set release and deadline values within the active fixture window. Open the job, use **Set readiness**, then **Add scheduling requirement**. Choose capability `ACADEMIC_RAIL_STAGE`, enter operation code `ACADEMIC_RAIL_STAGE` and resource role code `RAIL_BAY`. These codes match the R2 academic profile and grants.
5. Open Optimization, select the new job and check eligibility within the current fixture window. Include the eligible job and request a proposal. The server evaluates clearance, visit state, effective profiles, capability links and availability.
6. As customs dispatch, use **Create pending dispatch** and choose the same container, mode, optional rail bay, destination and planned time. Open the pending record to edit the bay. Reload to verify the change. Use **Cancel dispatch** to verify that the record remains visible as `CANCELLED`.
7. Reload the job and follow its container, visit and vessel links. Open the assigned yard slot and compare its occupancy with its container list. Check the Operations Center's current counts.
8. As ADMIN, use **Resources** to manage records. The resource detail shows type, status, percentages, position and version. The terminal remains the resource visualization.

If a versioned update or cancellation reports a stale version, use **Reload record**, review the latest values, then reopen the action. The forms do not resubmit using a newer version automatically. For the forms without versioned API contracts, only the changed fields are submitted.

## R4 acceptance evidence

The disposable academic project `portsync-r4-check` used vessel and visit IDs `4`, containers `R4-VERIFY-C1` and `R4-VERIFY-C2`, yard slots `R4-VERIFY-A` and `R4-VERIFY-B`, job `9`, dispatch `4`, and resource `R4-VERIFY-BAY`. The connected job, visit and dispatch were cancelled through their ordinary controls after verification. The empty test slot and the unreferenced test resource were deleted through their ordinary controls. Their audit events remained available in the verification database.

On December 5, 2026 the proposal used 19:05–20:05 UTC. Job 9 received RB1 at 19:05–19:08 UTC using synthetic profile 1 version 1. CP-SAT reported `OPTIMAL` and independent validation reported `VALID`. The verification database showed zero plans, reservations, commands and simulation runs.
