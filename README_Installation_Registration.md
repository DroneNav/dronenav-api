# DroneNav Installation Registration

## Overview

DroneNav supports the registration of independent installations to facilitate federation requirements across cooperating DroneNav networks. A registration service exists at `https://registry.dronenav.org`.

Registration is optional. An independent DroneNav installation can operate normally without participating in federation. Registration does not transfer operational control of the installation or its network resources.

## Registering an Installation

Registration is an administrative process. The installation administrator must request registration and obtain a registration key before enabling registration within the local DroneNav installation.

### Installation Configuration

1. Open the existing `.env` file in the DroneNav API application directory.
2. Add the following configuration entry, replacing the placeholder with the registration key supplied to the administrator:

   ```dotenv
   DRONENAV_REGISTRATION_KEY=<registration-key>
   ```

3. Ensure that the `.env` file is accessible only to the installation account:

   ```bash
   chmod 600 .env
   ```

4. Restart the DroneNav API application using the installation's normal application restart procedure.

No Drupal configuration or additional application is required.

## Registration Key Management

The registration key is a confidential installation credential. It must not be published, committed to source control or included in application logs.

During the first authenticated resource communication using a newly issued initial registration key, DroneNav automatically receives and stores a replacement key in the existing `.env` file. No additional configuration entry or manual key replacement is required.

The application account must have sufficient permissions to update the `.env` file and create and maintain its registration lock file under `~/locks/`.

If the replacement key is lost or cannot be saved, the installation administrator must arrange a new registration.

## Registered Network Resources

Registration supports the communication of the operational status of Sites and DronePorts belonging to the installation.

| Local operation | Registration behavior |
| --- | --- |
| Activation or reactivation | Communicates the resource's current identifying attributes, geometry and active status. |
| Deactivation | Communicates the inactive status of the resource. |
| Deletion | Communicates the removal of the resource. |
| Site package activation or deactivation | Communicates the applicable status of the Site and its associated DronePorts. |

Creating or editing a resource does not initiate registration communication. Zones, Routes and other network resources are not included in the current registration process.

Registration does not automatically transmit an installation's existing network inventory when enabled. Resource communication occurs as applicable lifecycle operations are completed.

## Operational Independence

The local DroneNav installation remains authoritative for its network resources and operational decisions.

Registration communications are initiated after successful local lifecycle operations and are processed asynchronously. They do not determine the outcome of local activation, deactivation or deletion operations.

All registration communications use HTTPS. If the registration service is unavailable or communication fails, local DroneNav operations continue independently.

## Disabling Registration

To disable registration communications locally:

1. Remove `DRONENAV_REGISTRATION_KEY` from the installation's `.env` file.
2. Restart the DroneNav API application.

Disabling registration locally does not itself communicate the removal of previously registered resources. Contact the registration administrator if the installation is withdrawing from federation.

