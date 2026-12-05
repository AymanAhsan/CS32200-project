# Login and registration sequence diagrams

Each diagram numbers its messages and marks every participant as a «boundary», «control» or «entity» class. Names match the design report: `AuthService`, `FaceRecognizer`, `VoiceRecognizer`, `Trainer` and `Store`.

## UC-01 · Log in and log out

```mermaid
sequenceDiagram
    autonumber
    actor User as Customer or store manager
    participant Login as «boundary» Login page
    participant Auth as «control» AuthService
    participant Face as «control» FaceRecognizer
    participant Voice as «control» VoiceRecognizer
    participant Store as «entity» Store (users)
    User->>Login: Take photo and/or record clip, press Log in
    Login->>Auth: login(face, voice)
    opt Face photo given
        Auth->>Face: predict(photo)
        Face->>Face: detect() and crop the largest face
        alt No face in photo
            Face-->>Auth: AuthError "No face detected, try again"
        else Face found
            Face-->>Auth: (user ID or stranger, confidence)
        end
    end
    opt Voice clip given
        Auth->>Voice: predict(clip)
        Voice->>Voice: Trim silence, extract MFCC features
        alt Silent or shorter than 1 second
            Voice-->>Auth: AuthError "No voice detected, try again"
        else Usable clip
            Voice-->>Auth: (user ID or stranger, confidence)
        end
    end
    Auth->>Auth: decide_login(face result, voice result)
    alt Stranger, or confidence below FACE_THRESHOLD / VOICE_THRESHOLD
        Auth-->>Login: AuthError "Not recognised"
    else Face and voice name different users
        Auth-->>Login: AuthError "Login rejected"
    else Same recognised user
        Auth->>Store: get_user(user ID)
        Store-->>Auth: User record
        alt No such account
            Auth-->>Login: AuthError "Not recognised"
        else Account suspended
            Auth-->>Login: AuthError "Your account is suspended, ask the SU to reopen it"
        else Active account
            Auth-->>Login: User
            Login->>Login: Session user ID = user ID
            Login-->>User: Open home page as RC, VC or SU
        end
    end
    Login-->>User: Show error message (on any rejection)
    User->>Login: Press Log out
    Login->>Login: Clear session user ID (role becomes VS)
    Login-->>User: Open home page as visitor
```

## UC-13 · Register

```mermaid
sequenceDiagram
    autonumber
    actor Visitor
    participant Register as «boundary» Register page
    participant Auth as «control» AuthService
    participant Face as «control» FaceRecognizer
    participant Voice as «control» VoiceRecognizer
    participant Trainer as «control» Trainer
    participant Store as «entity» Store (users, samples, models)
    Visitor->>Register: Enter name and user ID
    loop Until N photos and/or N clips are kept
        Visitor->>Register: Capture photo or clip
        alt Photo
            Register->>Auth: usable_faces([photo])
            Auth->>Face: crop(photo)
        else Clip
            Register->>Auth: usable_clips([clip])
            Auth->>Voice: clip_features(clip)
        end
        alt No face, or silent / short clip
            Auth-->>Register: Not usable
            Register-->>Visitor: "No face / voice detected, try again"
        else Usable
            Auth-->>Register: Usable
            Register->>Register: Keep sample, update count
        end
    end
    Visitor->>Register: Press Register
    Register->>Auth: register(name, user ID, photos, clips)
    Auth->>Store: uid_unused(user ID)
    alt Empty name, invalid or taken user ID
        Auth-->>Register: AuthError "Rejected"
    else Fewer than N usable samples
        Auth-->>Register: AuthError "Please recapture"
    else Valid request
        Auth->>Store: save_samples(user ID, photos, clips)
        Auth->>Trainer: retrain(face and/or voice)
        Trainer->>Store: Read all samples and stranger samples
        Trainer->>Trainer: Train YOLO face classifier and MFCC + SVM voice model
        alt Training fails
            Trainer->>Trainer: Restore previous models
            Trainer-->>Auth: TrainingError
            Auth->>Store: remove_samples(user ID)
            Auth-->>Register: AuthError "Error, account not created"
        else Training succeeds
            Trainer->>Store: save_model(face and voice records)
            Trainer-->>Auth: Model records
            Auth->>Store: create_user(user ID, name, RC, balance 0, warnings 0, purchases 0)
            Store-->>Auth: New RC account
            Auth-->>Register: User
            Register-->>Visitor: "Registered - you can now log in"
        end
    end
    Register-->>Visitor: Show error message (on any rejection)
```
