package mx.inventariointeligente.shared

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.Button
import androidx.compose.material.IconButton
import androidx.compose.material.LocalContentColor
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedTextField
import androidx.compose.material.Surface
import androidx.compose.material.Text
import androidx.compose.material.lightColors
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val Ink = Color(0xFF102E32)
private val Page = Color(0xFFF0F5F2)
private val Accent = Color(0xFF006453)
internal val InventoryColors = lightColors(primary = Accent, background = Page, onBackground = Ink, onSurface = Ink)
private val usernameFormat = Regex("^[a-z][a-z0-9_]{2,31}$")

@Composable
fun InventoryApp(
    api: AuthApi,
    pushNotice: PushNoticeLink? = null,
    onPushNoticeHandled: () -> Unit = {},
    androidPush: (@Composable (ActiveSession) -> AndroidPushControls)? = null,
    serverSettings: @Composable (Boolean) -> Unit = {},
) {
    var session by remember(api) { mutableStateOf<ActiveSession?>(null) }
    val pendingMovements = remember(api) { mutableStateMapOf<Pair<String, String>, PendingStockMovement>() }
    val pendingOrders = remember(api) { mutableStateMapOf<String, PendingPurchaseOrder>() }
    val pendingActivations = remember(api) { mutableStateMapOf<Pair<String, String>, PendingPurchaseActivation>() }
    val pendingReceipts = remember(api) { mutableStateMapOf<Pair<String, String>, PendingPurchaseReceipt>() }
    val pendingPlans = remember(api) { mutableStateMapOf<String, PendingProductionPlan>() }
    val pendingTransitions = remember(api) { mutableStateMapOf<Pair<String, String>, PendingProductionTransition>() }
    val pendingProductionChanges = remember(api) { mutableStateMapOf<Pair<String, String>, PendingProductionChange>() }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val current = session

    LaunchedEffect(current) {
        if (current != null) {
            delay(current.expiresInSeconds * 1_000L)
            session = null
            error = "Tu sesión venció. Vuelve a iniciar sesión."
        }
    }

    MaterialTheme(colors = InventoryColors) {
        if (current != null) {
            val pushControls = if (current.profile.role.canReadInbox) androidPush?.invoke(current) else null
            InventoryWorkspace(
                api, current, pendingMovements, pendingOrders, pendingActivations, pendingReceipts, pendingPlans,
                pendingTransitions, pendingProductionChanges, busy, error,
                pushNotice = pushNotice,
                onPushNoticeHandled = onPushNoticeHandled,
                pushControls = pushControls,
                onSessionExpired = { message ->
                    if (session === current) {
                        session = null
                        error = message
                    }
                },
                onLogout = {
                    busy = true
                    error = null
                    scope.launch {
                        try {
                            api.logout(current)
                            session = null
                        } catch (failure: AuthFailure) {
                            if (session === current) error = failure.message
                        } finally {
                            busy = false
                        }
                    }
                },
            )
        } else BoxWithConstraints(
            Modifier.fillMaxSize().background(Page).systemBarsPadding(),
            contentAlignment = Alignment.Center,
        ) {
            val wide = maxWidth >= 720.dp
            Row(
                Modifier.widthIn(max = 920.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                    .padding(if (wide) 40.dp else 20.dp),
                horizontalArrangement = Arrangement.spacedBy(20.dp),
            ) {
                if (wide) {
                    Surface(
                        Modifier.weight(1f).heightIn(min = 420.dp),
                        shape = RoundedCornerShape(24.dp), color = Ink, contentColor = Color.White,
                    ) {
                        Box(Modifier.padding(32.dp), contentAlignment = Alignment.CenterStart) {
                            ProductTitle()
                        }
                    }
                }
                Surface(
                    Modifier.weight(1.12f).heightIn(min = if (wide) 420.dp else 0.dp),
                    shape = RoundedCornerShape(24.dp),
                ) {
                    Column(
                        Modifier.fillMaxWidth().padding(if (wide) 32.dp else 24.dp),
                        verticalArrangement = Arrangement.spacedBy(18.dp, Alignment.CenterVertically),
                    ) {
                        if (!wide) ProductTitle()
                        LoginForm(busy, error) { username, password ->
                            if (!busy) {
                                busy = true
                                error = null
                                scope.launch {
                                    try {
                                        session = api.login(username, password)
                                    } catch (failure: AuthFailure) {
                                        error = failure.message
                                    } finally {
                                        busy = false
                                    }
                                }
                            }
                        }
                        serverSettings(busy)
                    }
                }
            }
        }
    }
}

@Composable
private fun ProductTitle() {
    Text("Inventario\nInteligente", fontSize = 38.sp, lineHeight = 40.sp, fontWeight = FontWeight.Bold)
}

@Composable
private fun LoginForm(busy: Boolean, serverError: String?, submit: (String, String) -> Unit) {
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var passwordVisible by remember { mutableStateOf(false) }
    var validation by remember { mutableStateOf<String?>(null) }
    val focus = LocalFocusManager.current

    fun signIn() {
        if (busy) return
        val name = username.trim()
        validation = when {
            !name.matches(usernameFormat) -> "Escribe un usuario de 3 a 32 caracteres en minúsculas."
            password.isEmpty() -> "Escribe tu contraseña."
            else -> null
        }
        if (validation == null) {
            val entered = password
            password = ""
            passwordVisible = false
            focus.clearFocus()
            submit(name, entered)
        }
    }

    Text("Iniciar sesión", style = MaterialTheme.typography.h5, fontWeight = FontWeight.SemiBold)
    OutlinedTextField(
        username, { username = it.take(32); validation = null }, Modifier.fillMaxWidth(),
        label = { Text("Usuario") }, singleLine = true, enabled = !busy,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, imeAction = ImeAction.Next),
    )
    OutlinedTextField(
        password, { password = it.take(128); validation = null }, Modifier.fillMaxWidth(),
        label = { Text("Contraseña") }, singleLine = true, enabled = !busy,
        visualTransformation = if (passwordVisible) VisualTransformation.None else PasswordVisualTransformation(),
        trailingIcon = {
            val label = if (passwordVisible) "Ocultar contraseña" else "Mostrar contraseña"
            val color = LocalContentColor.current
            IconButton(
                onClick = { passwordVisible = !passwordVisible },
                enabled = !busy,
                modifier = Modifier.semantics { contentDescription = label },
            ) {
                Canvas(Modifier.size(24.dp)) {
                    val unit = size.width / 24f
                    val stroke = 1.6f * unit
                    val outline = Path().apply {
                        moveTo(2 * unit, 12 * unit)
                        quadraticTo(12 * unit, 0f, 22 * unit, 12 * unit)
                        quadraticTo(12 * unit, 24 * unit, 2 * unit, 12 * unit)
                        close()
                    }
                    drawPath(outline, color, style = Stroke(stroke))
                    drawCircle(color, radius = 3 * unit, style = Stroke(stroke))
                    if (passwordVisible) {
                        drawLine(color, Offset(4 * unit, 4 * unit), Offset(20 * unit, 20 * unit),
                            strokeWidth = stroke, cap = StrokeCap.Round)
                    }
                }
            }
        },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { signIn() }),
    )
    ErrorMessage(validation ?: serverError)
    Button(
        onClick = { signIn() }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy,
    ) { Text(if (busy) "Verificando…" else "Entrar") }
}

@Composable
internal fun ErrorMessage(message: String?) {
    if (message != null) Text(message, color = MaterialTheme.colors.error)
}
