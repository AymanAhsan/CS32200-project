# Account use case sequence diagrams

## UC-06 · Checkout

```mermaid
sequenceDiagram
    autonumber
    actor Customer
    participant Cart as «boundary» Cart page
    participant Accounts as «control» Account service
    participant Rules as «control» Purchase rules
    participant Store as «entity» Store records
    Customer->>Cart: Submit checkout
    Cart->>Accounts: checkout(user ID, cart)
    Accounts->>Store: Read current user, books and prices under lock
    alt Inactive customer, empty cart or missing book
        Accounts-->>Cart: Return validation error
        Cart-->>Customer: Display reason
    else Valid purchase
        Accounts->>Rules: compute_cost(subtotal, customer)
        Rules-->>Accounts: Return discount and fine
        alt Final balance below zero
            Accounts->>Accounts: Suspend customer for balance
        else Final balance at or above zero
            Accounts->>Rules: check_promotion(updated customer)
            Rules-->>Accounts: Return current or promoted membership
        end
        Accounts->>Store: Load finance summary
        Accounts->>Store: Commit order, user, finance and activity
        Store-->>Accounts: Confirm durable purchase
        Accounts-->>Cart: Return order and updated customer
        Cart-->>Customer: Display receipt and membership or suspension
    end
```

## UC-10 · Deposit and reopen

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Customer or store manager
    participant Page as «boundary» Account or Manage accounts page
    participant Accounts as «control» Account service
    participant Rules as «control» Account rules
    participant Store as «entity» User records
    Operator->>Page: Submit deposit or reopen
    alt Deposit
        Page->>Accounts: deposit(actor ID, customer ID, amount)
        Accounts->>Store: Read current actor and target under lock
        alt Active same customer or manager, positive deposit
            Accounts->>Store: Save new balance
            Accounts-->>Page: Return updated account
        else Invalid deposit or access denied
            Accounts-->>Page: Return validation error
        end
    else Reopen
        Page->>Accounts: reopen(manager ID, customer ID)
        Accounts->>Store: Verify manager and read suspended customer under lock
        Accounts->>Rules: reopen_account(customer)
        alt Balance suspension with positive balance, or warning suspension
            Rules-->>Accounts: Return active customer, reset warnings when applicable
            Accounts->>Store: Save active account
            Accounts-->>Page: Return updated account
        else Account cannot be reopened
            Rules-->>Accounts: Return reason
            Accounts-->>Page: Return validation error
        end
    end
    Page-->>Operator: Display result
```
