// Create a Pub/Sub topic for processor_queue.

resource "google_pubsub_topic" "processor_queue" {
  project = var.project_id
  name     = "processor_queue_topic"
  provider = google-beta
  depends_on = [
    google_project_service.project
  ]
}


resource "google_pubsub_subscription" "processor_queue" {
  name  = "processor_queue_subs"
  project = var.project_id
  topic = google_pubsub_topic.processor_queue.name

  ack_deadline_seconds = 600

  expiration_policy {
    ttl = ""
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  push_config {
    push_endpoint = "${var.backend_url}/api/v1/processor/_handle"

    oidc_token {
      service_account_email = google_service_account.service_account_pubsub_push.email
      audience              = var.backend_url
    }

    attributes = {
      x-goog-version = "v1"
    }
  }

  depends_on = [
    google_service_account_iam_member.pubsub_push_token_creator
  ]
}

// Create a Pub/Sub topic for conversion_queue.

resource "google_pubsub_topic" "conversion_queue" {
  project = var.project_id
  name     = "conversion_queue_topic"
  provider = google-beta
  depends_on = [
    google_project_service.project
  ]
}



resource "google_pubsub_subscription" "conversion_queue" {
  name  = "conversion_queue_subs"
  project = var.project_id
  topic = google_pubsub_topic.conversion_queue.name

  ack_deadline_seconds = 600

  expiration_policy {
    ttl = ""
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  push_config {
    push_endpoint = "${var.backend_url}/api/v1/processor/convert/_handle"

    oidc_token {
      service_account_email = google_service_account.service_account_pubsub_push.email
      audience              = var.backend_url
    }

    attributes = {
      x-goog-version = "v1"
    }
  }

  depends_on = [
    google_service_account_iam_member.pubsub_push_token_creator
  ]
}

// Create a Pub/Sub topic for kb_processing.

resource "google_pubsub_topic" "kb_processing" {
  project = var.project_id
  name     = "kb_processing_topic"
  provider = google-beta
  depends_on = [
    google_project_service.project
  ]
}

resource "google_pubsub_subscription" "kb_processing" {
  name  = "kb_processing_subs"
  project = var.project_id
  topic = google_pubsub_topic.kb_processing.name

  ack_deadline_seconds = 600

  expiration_policy {
    ttl = ""
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  push_config {
    push_endpoint = "${var.backend_url}/api/v1/admin/knowledge-base/process-message"

    oidc_token {
      service_account_email = google_service_account.service_account_pubsub_push.email
      audience              = var.backend_url
    }

    attributes = {
      x-goog-version = "v1"
    }
  }

  depends_on = [
    google_service_account_iam_member.pubsub_push_token_creator
  ]
}
