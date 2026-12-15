// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Present page — `/decks/present/#<deckId>`, behind the sign-in of the (authenticated) layout.
 * See PresentView.
 */

"use client"

import { useAuth } from "@/hooks/useAuth"
import { PresentView } from "@/components/deck/PresentView"

export default function PresentPage() {
  const auth = useAuth()
  return <PresentView idToken={auth.user?.id_token} />
}
